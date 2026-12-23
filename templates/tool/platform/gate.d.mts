import type { IncomingMessage, ServerResponse } from 'node:http';

export interface GateOptions {
  env?: Record<string, string | undefined>;
  failDelayMs?: number;
  upstream?: { host: string; port: number };
}

export function createGate(options?: GateOptions): {
  handler: (req: IncomingMessage, res: ServerResponse) => Promise<void>;
  setReady: (ready: boolean) => void;
};
