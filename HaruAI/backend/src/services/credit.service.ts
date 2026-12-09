import { userRepository, UserRepository } from '../repositories/user.repository';

export class CreditService {
  constructor(private userRepo: UserRepository = userRepository) {}

  async deductCredits(userId: string, amount: number): Promise<boolean> {
    const user = await this.userRepo.findById(userId);
    if (!user || user.credits < amount) {
      return false;
    }
    await this.userRepo.updateCredits(userId, -amount);
    return true;
  }

  async refundCredits(userId: string, amount: number, reason: string): Promise<void> {
    console.log(`[Refund] Hoàn ${amount} Xu cho User ${userId}. Lý do: ${reason}`);
    await this.userRepo.updateCredits(userId, amount);
  }

  async addCredits(userId: string, amount: number): Promise<number> {
    const user = await this.userRepo.updateCredits(userId, amount);
    return user ? user.credits : 0;
  }
}

export const creditService = new CreditService();
