import { Transaction, TransactionStatus } from '../models/Transaction';

export class TransactionRepository {
  private transactions: Map<string, Transaction> = new Map();

  async findById(id: string): Promise<Transaction | null> {
    return this.transactions.get(id) || null;
  }

  async findByPaymentCode(paymentCode: string): Promise<Transaction | null> {
    for (const tx of this.transactions.values()) {
      if (tx.paymentCode.trim().toUpperCase() === paymentCode.trim().toUpperCase()) {
        return tx;
      }
    }
    return null;
  }

  async create(tx: Transaction): Promise<Transaction> {
    this.transactions.set(tx.id, tx);
    return tx;
  }

  async updateStatus(id: string, status: TransactionStatus, payload?: Record<string, any>): Promise<Transaction | null> {
    const tx = this.transactions.get(id);
    if (!tx) return null;
    tx.status = status;
    if (payload) tx.webhookPayload = payload;
    return tx;
  }

  async findByUserId(userId: string): Promise<Transaction[]> {
    return Array.from(this.transactions.values()).filter(tx => tx.userId === userId);
  }
}

export const transactionRepository = new TransactionRepository();
