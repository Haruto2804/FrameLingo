import { Router } from 'express';
import authRoutes from './auth.routes';
import jobRoutes from './job.routes';
import paymentRoutes from './payment.routes';
import settingsRoutes from './settings.routes';
import queueRoutes from './queue.routes';
import voiceRoutes from './voice.routes';

const router = Router();

router.use('/auth', authRoutes);
router.use('/jobs', jobRoutes);
router.use('/queue', queueRoutes);
router.use('/payments', paymentRoutes);
router.use('/settings', settingsRoutes);
router.use('/voices', voiceRoutes);

router.get('/health', (req, res) => {
  res.json({
    status: 'online',
    service: 'HaruAI API Gateway',
    timestamp: new Date().toISOString(),
  });
});

export default router;
