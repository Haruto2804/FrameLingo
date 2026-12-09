"""
Shortlink Bypasser module for AutomationBot.
Extracts destination URLs from encrypted and monetized shortlinks.
Features:
- Livewire 3 / Laravel payload resolver (1shortlink.com).
- Query & Base64 parameter unmasking (?url=, ?dest=, ?target=...).
- Chained/Nested shortlink recursion (unwrapping up to 5 hops).
- In-memory cache for instant repeated lookups.
- Pure Python standard library (zero external dependencies).
"""
import base64
import html
import http.cookiejar
import json
import logging
import re
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)

# In-memory cache: {shortlink_url: resolved_destination_url}
RESOLVE_CACHE: dict[str, str] = {}

# Query parameter keys commonly used by ad-wrappers and redirectors
PARAM_KEYS = ['url', 'dest', 'target', 'link', 'r', 'redirect', 'to', 'next', 'dl', 'go']

DEFAULT_HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/124.0.0.0 Safari/537.36'
    )
}


def extract_nested_param_url(url: str) -> str:
    """
    Inspects query parameters for embedded target URLs (raw or base64 encoded).
    Returns the unmasked URL if found, else original URL.
    """
    parsed = urllib.parse.urlparse(url)
    qs = urllib.parse.parse_qs(parsed.query)

    for key in PARAM_KEYS:
        if key in qs and qs[key]:
            raw_val = qs[key][0].strip()
            unquoted = urllib.parse.unquote(raw_val).strip()

            if unquoted.startswith(('http://', 'https://')):
                return unquoted

            # Attempt base64 decode if plausible
            if len(raw_val) > 8 and not raw_val.startswith('http'):
                try:
                    # Pad if needed
                    padded = raw_val + '=' * (-len(raw_val) % 4)
                    decoded = base64.b64decode(padded).decode('utf-8', errors='ignore').strip()
                    if decoded.startswith(('http://', 'https://')):
                        return decoded
                except Exception:
                    pass

    return url


def bypass_1shortlink(target_url: str) -> str:
    """
    Bypass 1shortlink.com / link-encrypted redirection chain.
    Directly invokes Livewire's resolveLink backend method and follows the redirect chain.
    """
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    # Step 1: GET page to extract CSRF, update endpoint, and Livewire snapshot
    req1 = urllib.request.Request(target_url, headers=DEFAULT_HEADERS)
    resp1 = opener.open(req1, timeout=15)
    page_html = resp1.read().decode('utf-8', errors='ignore')

    csrf_m = re.search(r'data-csrf="([^"]+)"', page_html)
    update_uri_m = re.search(r'data-update-uri="([^"]+)"', page_html)
    snapshot_m = re.search(r'wire:snapshot="([^"]+)"', page_html)

    if not snapshot_m:
        raise ValueError("Không tìm thấy dữ liệu Livewire trên trang. Link có thể đã hết hạn.")

    csrf = csrf_m.group(1) if csrf_m else ''
    update_uri = (
        update_uri_m.group(1)
        if update_uri_m
        else 'https://1shortlink.com/livewire/update'
    )
    snapshot = html.unescape(snapshot_m.group(1))

    # Step 2: Call Livewire's resolveLink method
    payload = {
        '_token': csrf,
        'components': [
            {
                'snapshot': snapshot,
                'updates': {},
                'calls': [{'path': '', 'method': 'resolveLink', 'params': []}],
            }
        ],
    }

    post_headers = {
        **DEFAULT_HEADERS,
        'Content-Type': 'application/json',
        'X-CSRF-TOKEN': csrf,
        'X-Livewire': 'true',
        'Referer': target_url,
    }
    req2 = urllib.request.Request(
        update_uri,
        data=json.dumps(payload).encode('utf-8'),
        headers=post_headers,
    )
    resp2 = opener.open(req2, timeout=15)
    result = json.loads(resp2.read().decode('utf-8'))

    # Step 3: Extract redirectUrl
    component_snapshot_raw = result['components'][0]['snapshot']
    component_data = json.loads(component_snapshot_raw)
    redirect_url = component_data.get('data', {}).get('redirectUrl')

    if not redirect_url:
        raise ValueError("Máy chủ 1shortlink không trả về đường dẫn chuyển hướng.")

    # Step 4: Follow redirectUrl to final location
    req3 = urllib.request.Request(
        redirect_url, headers={**DEFAULT_HEADERS, 'Referer': target_url}
    )
    resp3 = opener.open(req3, timeout=15)
    final_url = resp3.geturl()

    # Step 5: Check if query contains nested url
    return extract_nested_param_url(final_url)


def resolve_single_hop(target_url: str) -> str:
    """Resolves one level of shortlink or redirect."""
    # First unmask query params if already visible in URL
    unmasked = extract_nested_param_url(target_url)
    if unmasked != target_url:
        return unmasked

    parsed = urllib.parse.urlparse(target_url)
    domain = parsed.netloc.lower()

    if '1shortlink.com' in domain:
        return bypass_1shortlink(target_url)

    # Generic HTTP redirect follower
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    req = urllib.request.Request(target_url, headers=DEFAULT_HEADERS)
    resp = opener.open(req, timeout=15)
    dest = resp.geturl()

    return extract_nested_param_url(dest)


def bypass_shortlink(target_url: str, max_hops: int = 5) -> str:
    """
    Main entry point with caching and chained unwrap loop.
    Unwraps nested shortlinks up to max_hops.
    """
    clean_url = target_url.strip()
    if clean_url in RESOLVE_CACHE:
        logger.info(f"Cache hit for shortlink: {clean_url}")
        return RESOLVE_CACHE[clean_url]

    current_url = clean_url
    visited = set()

    for _ in range(max_hops):
        if current_url in visited:
            break
        visited.add(current_url)

        next_url = resolve_single_hop(current_url)
        if next_url == current_url:
            break
        current_url = next_url

    # Cache successful result
    RESOLVE_CACHE[clean_url] = current_url
    return current_url
