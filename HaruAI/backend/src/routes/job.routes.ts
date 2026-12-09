import { Router } from 'express';
import multer from 'multer';
import path from 'path';
import fs from 'fs';
import { videoJobController } from '../controllers/job.controller';

const router = Router();

const uploadsDir = path.resolve(__dirname, '../../public/uploads');
if (!fs.existsSync(uploadsDir)) {
  fs.mkdirSync(uploadsDir, { recursive: true });
}

const storage = multer.diskStorage({
  destination: (_req, _file, cb) => cb(null, uploadsDir),
  filename: (_req, file, cb) => {
    const ext = path.extname(file.originalname) || '.mp4';
    cb(null, `upload_${Date.now()}_${Math.random().toString(36).substring(7)}${ext}`);
  },
});

const allowedVideoExtensions = new Set(['.mp4', '.mov', '.mkv', '.webm', '.avi', '.flv', '.ts', '.wmv', '.m4v']);

const upload = multer({
  storage,
  limits: { fileSize: 2048 * 1024 * 1024 }, // 2GB max
  fileFilter: (_req, file, cb) => {
    const ext = path.extname(file.originalname).toLowerCase();
    if (allowedVideoExtensions.has(ext) || file.mimetype.startsWith('video/')) {
      cb(null, true);
    } else {
      cb(new Error('Chỉ chấp nhận tải lên các tệp video (.mp4, .mov, .mkv, .webm, .avi)!'));
    }
  },
});

router.get('/', (req, res, next) => videoJobController.listJobs(req, res, next));
router.post('/', (req, res, next) => videoJobController.createJob(req, res, next));
router.post('/upload', upload.single('video'), (req, res, next) => videoJobController.uploadVideo(req, res, next));
router.post('/bot', upload.single('video'), (req, res, next) => videoJobController.uploadVideo(req, res, next));
router.post('/bot/upload', upload.single('video'), (req, res, next) => videoJobController.uploadVideo(req, res, next));
router.post('/transcribe', upload.single('video'), (req, res, next) => videoJobController.transcribeVideo(req, res, next));
router.post('/translate', (req, res, next) => videoJobController.translateSegments(req, res, next));
router.get('/:id', (req, res, next) => videoJobController.getJobStatus(req, res, next));
router.delete('/:id', (req, res, next) => videoJobController.deleteJob(req, res, next));
router.post('/:id/cancel', (req, res, next) => videoJobController.cancelJob(req, res, next));
router.patch('/:id/result', (req, res, next) => videoJobController.updateJobResult(req, res, next));
router.post('/trim', upload.single('video'), (req, res, next) => videoJobController.splitVideo(req, res, next));
router.post('/split', upload.single('video'), (req, res, next) => videoJobController.splitVideo(req, res, next));

export default router;
