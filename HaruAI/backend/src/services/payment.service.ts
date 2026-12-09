import { transactionRepository, TransactionRepository } from '../repositories/transaction.repository';
import { creditService, CreditService } from './credit.service';
import { Transaction } from '../models/Transaction';

export class PaymentService {
  constructor(
    private txRepo: TransactionRepository = transactionRepository,
    private creditSvc: CreditService = creditService
  ) {}

  /**
   * Generates a dynamic VietQR payment request for purchasing credits.
   * Rates:
   * 20.000đ = 100 Xu
   * 50.000đ = 300 Xu
   * 150.000đ = 1000 Xu
   */
  async createPaymentOrder(userId: string, amount: number): Promise<Transaction> {
    const creditsMap: Record<number, number> = {
      20000: 100,
      50000: 300,
      150000: 1000,
    };
    const creditsAdded = creditsMap[amount] || Math.floor(amount / 200);

    const randomSuffix = Math.floor(1000 + Math.random() * 9000);
    const paymentCode = `NAP ${randomSuffix}`;

    const tx: Transaction = {
      id: `tx_${Date.now()}_${randomSuffix}`,
      userId,
      amount,
      creditsAdded,
      paymentCode,
      status: 'PENDING',
      createdAt: new Date(),
    };

    return await this.txRepo.create(tx);
  }

  /**
   * Processes incoming Webhook from SePay / PayOS.
   * Guarantees Idempotency: Duplicate calls for the same transaction will not re-credit.
   */
  async handleWebhook(paymentCode: string, payload: Record<string, any>): Promise<{ success: boolean; message: string }> {
    const tx = await this.txRepo.findByPaymentCode(paymentCode);
    if (!tx) {
      return { success: false, message: `Transaction not found for code: ${paymentCode}` };
    }

    // Idempotency check: Already processed
    if (tx.status === 'SUCCESS') {
      return { success: true, message: 'Transaction was already processed successfully (Idempotent).' };
    }

    // Mark success and add credits
    await this.txRepo.updateStatus(tx.id, 'SUCCESS', payload);
    await this.creditSvc.addCredits(tx.userId, tx.creditsAdded);

    console.log(`[Payment] Nạp thành công: +${tx.creditsAdded} Xu cho User ${tx.userId} qua mã ${paymentCode}`);
    return { success: true, message: `Successfully credited ${tx.creditsAdded} Xu.` };
  }
}

export const paymentService = new PaymentService();
