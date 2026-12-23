import type { IncomingMessage, ServerResponse } from 'node:http';

export interface GateOptions {
  env?: Record<string, string | undefined>;
  upstream?: { host: string; port: number };
  now?: () => number;
}

export function createGate(options?: GateOptions): {
  handler: (req: IncomingMessage, res: ServerResponse) => Promise<void>;
  setReady: (ready: boolean) => void;
};
