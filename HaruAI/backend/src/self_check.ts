/**
 * Self-check script for HaruAI Backend MVC business logic.
 * Assert-based, no external testing frameworks.
 */
import { userRepository } from './repositories/user.repository';
import { videoJobService } from './services/job.service';
import { paymentService } from './services/payment.service';
import { User } from './models/User';

async function runBackendSelfChecks() {
  console.log('Running HaruAI Backend MVC Self-Checks...');

  // 1. Setup mock user with 20 initial credits
  const user: User = {
    id: 'usr_test_1',
    email: 'creator@haruai.vn',
    passwordHash: 'dummy_hash',
    credits: 20,
    createdAt: new Date(),
  };
  await userRepository.create(user);
  console.log('[OK] Mock user created with 20 Xu.');

  // 2. Create Job -> Should deduct 10 Xu
  const jobResult = await videoJobService.createJob({
    userId: user.id,
    sourceUrl: 'https://douyin.com/video/123456',
    costCredits: 10,
  });

  if (!jobResult.success || !jobResult.job) {
    throw new Error('Failed to create job with valid balance');
  }
  const userAfterDeduct = await userRepository.findById(user.id);
  if (userAfterDeduct?.credits !== 10) {
    throw new Error(`Expected 10 credits remaining, got ${userAfterDeduct?.credits}`);
  }
  console.log('[OK] Job created and 10 Xu locked (Remaining: 10 Xu).');

  // 3. Try to create Job with insufficient balance (cost 15 Xu, balance 10 Xu) -> Should fail
  const failedJobResult = await videoJobService.createJob({
    userId: user.id,
    sourceUrl: 'https://douyin.com/video/999999',
    costCredits: 15,
  });
  if (failedJobResult.success) {
    throw new Error('Job creation should have been rejected due to insufficient credits');
  }
  console.log('[OK] Over-draft prevented: Insufficient balance rejected.');

  // 4. Job failure -> Should trigger automated refund of 10 Xu
  await videoJobService.failJob(jobResult.job.id, 'Video link unreachable');
  const userAfterRefund = await userRepository.findById(user.id);
  if (userAfterRefund?.credits !== 20) {
    throw new Error(`Expected 20 credits after refund, got ${userAfterRefund?.credits}`);
  }
  console.log('[OK] Automated refund verified: User balance restored to 20 Xu upon job failure.');

  // 5. Payment Order generation -> VietQR
  const paymentTx = await paymentService.createPaymentOrder(user.id, 50000);
  if (paymentTx.creditsAdded !== 300 || !paymentTx.paymentCode.startsWith('NAP ')) {
    throw new Error(`Invalid payment order: credits=${paymentTx.creditsAdded}, code=${paymentTx.paymentCode}`);
  }
  console.log(`[OK] VietQR order created with code ${paymentTx.paymentCode} for 300 Xu.`);

  // 6. Webhook processing & Idempotency
  const webhookResult1 = await paymentService.handleWebhook(paymentTx.paymentCode, { amount: 50000 });
  if (!webhookResult1.success) {
    throw new Error('Webhook processing failed');
  }
  const userAfterPayment = await userRepository.findById(user.id);
  if (userAfterPayment?.credits !== 320) {
    throw new Error(`Expected 320 credits (20 + 300), got ${userAfterPayment?.credits}`);
  }

  // Duplicate webhook delivery -> must NOT add credits again
  const webhookResult2 = await paymentService.handleWebhook(paymentTx.paymentCode, { amount: 50000 });
  if (!webhookResult2.message.includes('Idempotent')) {
    throw new Error('Duplicate webhook was not handled idempotently');
  }
  const userAfterDuplicate = await userRepository.findById(user.id);
  if (userAfterDuplicate?.credits !== 320) {
    throw new Error(`Duplicate webhook caused double crediting! Credits: ${userAfterDuplicate?.credits}`);
  }
  console.log('[OK] Payment Webhook Idempotency verified: Duplicate payment webhook safely ignored.');

  console.log('All HaruAI Backend self-checks passed successfully!');
}

runBackendSelfChecks().catch((err) => {
  console.error('[FAIL]', err);
  process.exit(1);
});
