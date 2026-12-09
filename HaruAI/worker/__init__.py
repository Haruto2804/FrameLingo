"""HaruAI Worker package."""
import os
import sys

# Ensure global tools (FFmpeg, Python) are always available in PATH across all Windows accounts
if sys.platform == "win32":
    _extra_paths = [
        r"C:\ffmpeg\bin",
        r"C:\Users\ngohi\AppData\Local\Programs\Python\Python310",
        r"C:\Users\ngohi\AppData\Local\Programs\Python\Python310\Scripts",
    ]
    _cur_path = os.environ.get("PATH", "")
    _to_add = [p for p in _extra_paths if os.path.isdir(p) and p.lower() not in _cur_path.lower()]
    if _to_add:
        os.environ["PATH"] = ";".join(_to_add) + ";" + _cur_path


def setup_cuda_dll_paths():
    """Finds and registers NVIDIA CUDA runtime DLLs on Windows into PATH and DLL search paths."""
    if sys.platform != "win32":
        return
    try:
        import site
        search_roots = list(sys.path)
        if hasattr(site, "getsitepackages"):
            try:
                search_roots.extend(site.getsitepackages())
            except Exception:
                pass
        if hasattr(site, "getusersitepackages"):
            try:
                search_roots.append(site.getusersitepackages())
            except Exception:
                pass

        added_bins = []
        for p in search_roots:
            if not p or not os.path.isdir(p):
                continue
            nvidia_dir = os.path.join(p, "nvidia")
            if os.path.isdir(nvidia_dir):
                for sub in os.listdir(nvidia_dir):
                    bin_dir = os.path.join(nvidia_dir, sub, "bin")
                    if os.path.isdir(bin_dir):
                        added_bins.append(bin_dir)
                        if hasattr(os, "add_dll_directory"):
                            try:
                                os.add_dll_directory(bin_dir)
                            except Exception:
                                pass
            ct_dir = os.path.join(p, "ctranslate2")
            if os.path.isdir(ct_dir):
                added_bins.append(ct_dir)
                if hasattr(os, "add_dll_directory"):
                    try:
                        os.add_dll_directory(ct_dir)
                    except Exception:
                        pass

        if added_bins:
            os.environ["PATH"] = ";".join(added_bins) + ";" + os.environ.get("PATH", "")
    except Exception:
        pass


# Automatically configure CUDA DLL paths for all worker modules
setup_cuda_dll_paths()

