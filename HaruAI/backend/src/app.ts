import express, { Express } from 'express';
import cors from 'cors';
import path from 'path';
import routes from './routes';
import { errorHandler } from './middlewares/errorHandler';

export function createApp(): Express {
  const app = express();

  app.use(cors());
  app.use(express.json({ limit: '10mb' }));
  app.use(express.urlencoded({ extended: true }));

  // Serve outputs & series statically
  app.use('/outputs', express.static(path.resolve(__dirname, '../public/outputs')));
  app.use('/series', express.static(path.resolve(__dirname, '../public/series')));

  // Register API routes
  app.use('/api', routes);

  // Global Error Handler
  app.use(errorHandler);

  return app;
}
