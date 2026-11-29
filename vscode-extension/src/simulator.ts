/** Pure helpers: what to run for a board, and what to hand to Cortex-Debug. No VS Code API here. */

import * as net from "net";

export const BOARDS = {
  tm4c123: { device: "TM4C123GH6PM" },
  stm32f4: { device: "STM32F407VG" },
  stm32c031: { device: "STM32C031C6" },
} as const;

export type BoardKey = keyof typeof BOARDS;

export const DEFAULT_GDB_PORT = 3333;
export const LOCAL_HOST = "127.0.0.1";
export const PORT_POLL_MS = 200;
export const START_TIMEOUT_MS = 30_000;
export const RUN_TO_ENTRY = "main";

export interface VhbConfig {
  board?: string;
  program?: string;
  headless?: boolean;
  gdbPort?: number;
  runToEntryPoint?: string;
}

/** A Cortex-Debug launch configuration (VS Code's DebugConfiguration shape). */
export interface DebugConfig {
  type: string;
  request: string;
  name: string;
  [key: string]: unknown;
}

export interface Command {
  command: string;
  args: string[];
}

export function isBoard(value: string | undefined): value is BoardKey {
  return value !== undefined && Object.prototype.hasOwnProperty.call(BOARDS, value);
}

/** Problems with a launch configuration, in words for the user (empty: it is fine). */
export function validate(config: VhbConfig): string[] {
  const problems: string[] = [];
  if (!isBoard(config.board)) {
    problems.push(`"board" must be one of: ${Object.keys(BOARDS).join(", ")}.`);
  }
  if (!config.program) {
    problems.push('"program" must name the firmware ELF file.');
  }
  const port = config.gdbPort ?? DEFAULT_GDB_PORT;
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    problems.push('"gdbPort" must be a TCP port number (1-65535).');
  }
  return problems;
}

/** The command that starts the simulator for `config` (window and GDB server, or GDB server only). */
export function simulatorCommand(python: string, config: VhbConfig): Command {
  const port = String(config.gdbPort ?? DEFAULT_GDB_PORT);
  const args = config.headless
    ? ["-u", "-m", "simulator.debug", "--board", String(config.board), "--port", port]
    : ["-u", "-m", "simulator_gui", "--board", String(config.board), "--gdb-port", port];
  return { command: python, args };
}

/** The launch configuration that makes Cortex-Debug connect to the running simulator. */
export function cortexDebugConfig(
  config: VhbConfig,
  name: string,
  cwd: string,
): DebugConfig {
  const port = config.gdbPort ?? DEFAULT_GDB_PORT;
  const entry = config.runToEntryPoint ?? RUN_TO_ENTRY;
  return {
    type: "cortex-debug",
    request: "launch",
    name,
    servertype: "external",
    gdbTarget: `${LOCAL_HOST}:${port}`,
    cwd,
    executable: config.program,
    device: isBoard(config.board) ? BOARDS[config.board].device : undefined,
    ...(entry ? { runToEntryPoint: entry } : {}),
    overrideLaunchCommands: ["-target-download", 'interpreter-exec console "monitor reset"'],
    overrideRestartCommands: ['interpreter-exec console "monitor reset"'],
  };
}

export function isPortOpen(port: number, host: string = LOCAL_HOST): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = net.connect({ port, host });
    socket.once("connect", () => {
      socket.destroy();
      resolve(true);
    });
    socket.once("error", () => {
      socket.destroy();
      resolve(false);
    });
  });
}

/** Resolves once `port` accepts connections; rejects after `timeoutMs` or when `abort()` is true. */
export async function waitForPort(
  port: number,
  timeoutMs: number = START_TIMEOUT_MS,
  abort: () => boolean = () => false,
): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (!(await isPortOpen(port))) {
    if (abort()) {
      throw new Error("The simulator stopped before it was ready.");
    }
    if (Date.now() > deadline) {
      throw new Error(`The simulator did not open port ${port} within ${timeoutMs / 1000} s.`);
    }
    await new Promise((resolve) => setTimeout(resolve, PORT_POLL_MS));
  }
}

export function defaultPython(platform: string = process.platform): string {
  return platform === "win32" ? "python" : "python3";
}
