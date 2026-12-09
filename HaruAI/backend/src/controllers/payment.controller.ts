import { Request, Response, NextFunction } from 'express';
import { paymentService } from '../services/payment.service';

export class PaymentController {
  async createPaymentOrder(req: Request, res: Response, next: NextFunction) {
    try {
      const { userId, amount } = req.body;
      if (!userId || !amount) {
        return res.status(400).json({ success: false, error: 'userId and amount are required' });
      }

      const tx = await paymentService.createPaymentOrder(userId, Number(amount));

      // VietQR dynamic QR image URL format
      // https://img.vietqr.io/image/<BANK_ID>-<ACCOUNT_NO>-compact2.png?amount=<AMOUNT>&addInfo=<PAYMENT_CODE>
      const bankId = process.env.VIETQR_BANK_ID || 'MB';
      const accountNo = process.env.VIETQR_ACCOUNT_NO || '0987654321';
      const encodedContent = encodeURIComponent(tx.paymentCode);
      const qrImageUrl = `https://img.vietqr.io/image/${bankId}-${accountNo}-compact2.png?amount=${tx.amount}&addInfo=${encodedContent}`;

      res.status(201).json({
        success: true,
        data: {
          transactionId: tx.id,
          amount: tx.amount,
          creditsAdded: tx.creditsAdded,
          paymentCode: tx.paymentCode,
          qrImageUrl,
        },
        message: 'Tạo mã thanh toán VietQR thành công.',
      });
    } catch (err) {
      next(err);
    }
  }

  async handleWebhook(req: Request, res: Response, next: NextFunction) {
    try {
      // Optional security authorization check if webhook token is configured
      const expectedToken = process.env.SEPAY_WEBHOOK_TOKEN || process.env.PAYMENT_WEBHOOK_SECRET;
      if (expectedToken) {
        const authHeader = req.headers.authorization || '';
        const apiKeyHeader = (req.headers['x-api-key'] || req.headers['x-token']) as string | undefined;
        const isAuthorized =
          authHeader === `Bearer ${expectedToken}` ||
          authHeader === `Apikey ${expectedToken}` ||
          apiKeyHeader === expectedToken;

        if (!isAuthorized) {
          return res.status(401).json({ success: false, error: 'Unauthorized webhook call: Invalid authentication token.' });
        }
      }

      const payload = req.body;
      // Extract payment code from SePay or PayOS payload (e.g. content contains "NAP 1052")
      const content = payload.content || payload.description || payload.orderCode || '';
      const match = content.toString().match(/NAP\s*(\d+)/i);

      if (!match) {
        // Return 200 to acknowledge webhook even if irrelevant to avoid webhook retry loops
        return res.json({ success: false, message: 'No HaruAI payment code detected in transfer description' });
      }

      const paymentCode = `NAP ${match[1]}`;
      const result = await paymentService.handleWebhook(paymentCode, payload);

      res.json(result);
    } catch (err) {
      next(err);
    }
  }
}

export const paymentController = new PaymentController();
