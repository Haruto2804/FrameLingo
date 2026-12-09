import { Request, Response, NextFunction } from 'express';
import { userRepository } from '../repositories/user.repository';
import { User } from '../models/User';

export class AuthController {
  async register(req: Request, res: Response, next: NextFunction) {
    try {
      const { email, password } = req.body;
      if (!email || !password) {
        return res.status(400).json({ success: false, error: 'Email and password are required' });
      }

      const existing = await userRepository.findByEmail(email);
      if (existing) {
        return res.status(409).json({ success: false, error: 'Email already registered' });
      }

      const newUser: User = {
        id: `usr_${Date.now()}`,
        email,
        passwordHash: `hash_${password}`, // In production, use bcrypt
        credits: 20, // Free 20 Xu on signup
        createdAt: new Date(),
      };

      await userRepository.create(newUser);
      res.status(201).json({
        success: true,
        data: {
          id: newUser.id,
          email: newUser.email,
          credits: newUser.credits,
        },
        message: 'Đăng ký thành công! Tặng sẵn 20 Xu trải nghiệm.',
      });
    } catch (err) {
      next(err);
    }
  }

  async getProfile(req: Request, res: Response, next: NextFunction) {
    try {
      const userId = (req.query.userId as string) || (req.headers['x-user-id'] as string);
      if (!userId) {
        return res.status(400).json({ success: false, error: 'Missing userId' });
      }
      const user = await userRepository.findById(userId);
      if (!user) {
        return res.status(404).json({ success: false, error: 'User not found' });
      }
      res.json({
        success: true,
        data: {
          id: user.id,
          email: user.email,
          credits: user.credits,
        },
      });
    } catch (err) {
      next(err);
    }
  }
}

export const authController = new AuthController();
