export interface User {
  id: string;
  email: string;
  passwordHash: string;
  credits: number; // Defaults to 20 for free trial
  createdAt: Date;
}
