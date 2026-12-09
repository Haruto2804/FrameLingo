import { Router } from 'express';
import { paymentController } from '../controllers/payment.controller';

const router = Router();

router.post('/order', (req, res, next) => paymentController.createPaymentOrder(req, res, next));
router.post('/webhook', (req, res, next) => paymentController.handleWebhook(req, res, next));

export default router;
