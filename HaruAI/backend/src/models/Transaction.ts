export type TransactionStatus = 'PENDING' | 'SUCCESS' | 'FAILED';

export interface Transaction {
  id: string;
  userId: string;
  amount: number;         // e.g. 20000, 50000, 150000 VND
  creditsAdded: number;   // e.g. 100, 300, 1000 Xu
  paymentCode: string;    // e.g. "NAP 1052"
  status: TransactionStatus;
  webhookPayload?: Record<string, any>;
  createdAt: Date;
}
