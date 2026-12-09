import { Router } from 'express';
import { queueController } from '../controllers/queue.controller';

const router = Router();

router.post('/clean-urls', (req, res, next) => queueController.cleanUrls(req, res, next));
router.post('/batch-enqueue', (req, res, next) => queueController.batchEnqueue(req, res, next));
router.post('/start', (req, res, next) => queueController.startQueue(req, res, next));
router.post('/pause', (req, res, next) => queueController.pauseQueue(req, res, next));
router.get('/status', (req, res, next) => queueController.getStatus(req, res, next));
router.delete('/pending', (req, res, next) => queueController.clearPending(req, res, next));
router.delete('/jobs/:id', (req, res, next) => queueController.deleteJob(req, res, next));
router.patch('/jobs/:id', (req, res, next) => queueController.updateJob(req, res, next));

export default router;

