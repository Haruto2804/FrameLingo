import { Router } from 'express';
import { authController } from '../controllers/auth.controller';

const router = Router();

router.post('/register', (req, res, next) => authController.register(req, res, next));
router.get('/profile', (req, res, next) => authController.getProfile(req, res, next));

export default router;
