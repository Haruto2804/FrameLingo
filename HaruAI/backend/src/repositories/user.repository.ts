import { User } from '../models/User';

export class UserRepository {
  private users: Map<string, User> = new Map();

  constructor() {
    this.users.set('usr_test_1', {
      id: 'usr_test_1',
      email: 'creator@haruai.vn',
      passwordHash: 'dummy',
      credits: 50,
      createdAt: new Date(),
    });
  }

  async findById(id: string): Promise<User | null> {
    return this.users.get(id) || null;
  }

  async findByEmail(email: string): Promise<User | null> {
    for (const user of this.users.values()) {
      if (user.email.toLowerCase() === email.toLowerCase()) {
        return user;
      }
    }
    return null;
  }

  async create(user: User): Promise<User> {
    this.users.set(user.id, user);
    return user;
  }

  async updateCredits(userId: string, delta: number): Promise<User | null> {
    const user = this.users.get(userId);
    if (!user) return null;
    user.credits += delta;
    return user;
  }
}

export const userRepository = new UserRepository();
