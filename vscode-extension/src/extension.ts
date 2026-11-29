/** Adds the "Virtual Hardware Board" debug type: F5 starts the simulator, then Cortex-Debug connects. */

import { ChildProcess, execFile, spawn } from "child_process";
import * as vscode from "vscode";

import {
  VhbConfig,
  cortexDebugConfig,
  defaultPython,
  isPortOpen,
  simulatorCommand,
  validate,
  waitForPort,
  DEFAULT_GDB_PORT,
} from "./simulator";

const DEBUG_TYPE = "virtual-hardware-board";
const SETTINGS = "virtualHardwareBoard";
const SIMULATOR_ID = "vhbSimulatorId"; // marks the Cortex-Debug session we started
const IMPORT_CHECK = "import simulator_gui, unicorn";
const DEFAULT_BOARD = "tm4c123";
const DEFAULT_PROGRAM = "${workspaceFolder}/build/firmware.elf";

const output = vscode.window.createOutputChannel("Virtual Hardware Board");
const simulators = new Map<string, ChildProcess>();
let nextId = 0;

function pythonPath(): string {
  const configured = vscode.workspace.getConfiguration(SETTINGS).get<string>("pythonPath");
  return configured || defaultPython();
}

function run(command: string, args: string[]): Promise<boolean> {
  return new Promise((resolve) => {
    execFile(command, args, (error) => resolve(error === null));
  });
}

async function installSimulator(): Promise<boolean> {
  const source = vscode.workspace.getConfiguration(SETTINGS).get<string>("installSource");
  const python = pythonPath();
  output.show(true);
  output.appendLine(`> ${python} -m pip install "${source}"`);
  return vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title: "Installing the simulator..." },
    () =>
      new Promise<boolean>((resolve) => {
        const pip = spawn(python, ["-m", "pip", "install", "--upgrade", String(source)]);
        pip.stdout.on("data", (data) => output.append(String(data)));
        pip.stderr.on("data", (data) => output.append(String(data)));
        pip.on("error", (error) => {
          output.appendLine(String(error));
          resolve(false);
        });
        pip.on("close", (code) => resolve(code === 0));
      }),
  );
}

/** True when the simulator can be started; offers to install it when it is missing. */
async function ensureSimulator(): Promise<boolean> {
  if (await run(pythonPath(), ["-c", IMPORT_CHECK])) {
    return true;
  }
  const install = "Install";
  const answer = await vscode.window.showErrorMessage(
    `The simulator is not installed for ${pythonPath()} (it needs Python, Unicorn and PySide6).`,
    install,
  );
  return answer === install && (await installSimulator());
}

function startSimulator(config: VhbConfig): { process: ChildProcess; exited: () => boolean } {
  const { command, args } = simulatorCommand(pythonPath(), config);
  output.appendLine(`> ${command} ${args.join(" ")}`);
  const child = spawn(command, args);
  let done = false;
  child.stdout.on("data", (data) => output.append(String(data)));
  child.stderr.on("data", (data) => output.append(String(data)));
  child.on("error", (error) => output.appendLine(`Could not start: ${error}`));
  child.on("exit", () => {
    done = true;
  });
  return { process: child, exited: () => done };
}

async function launch(folder: vscode.WorkspaceFolder | undefined, config: VhbConfig & vscode.DebugConfiguration) {
  const port = config.gdbPort ?? DEFAULT_GDB_PORT;
  const id = String(++nextId);
  if (await isPortOpen(port)) {
    output.appendLine(`Using the simulator that is already listening on port ${port}.`);
  } else {
    const started = startSimulator(config);
    simulators.set(id, started.process);
    await waitForPort(port, undefined, started.exited);
  }
  const cwd = folder?.uri.fsPath ?? "";
  const cortex = { ...cortexDebugConfig(config, config.name, cwd), [SIMULATOR_ID]: id };
  await vscode.debug.startDebugging(folder, cortex);
}

class Provider implements vscode.DebugConfigurationProvider {
  resolveDebugConfiguration(
    _folder: vscode.WorkspaceFolder | undefined,
    config: vscode.DebugConfiguration,
  ): vscode.DebugConfiguration {
    if (config.type) {
      return config;
    }
    return { type: DEBUG_TYPE, request: "launch", name: "Debug on Virtual Hardware Board", board: DEFAULT_BOARD, program: DEFAULT_PROGRAM };
  }

  async resolveDebugConfigurationWithSubstitutedVariables(
    folder: vscode.WorkspaceFolder | undefined,
    config: vscode.DebugConfiguration,
  ): Promise<undefined> {
    const problems = validate(config as VhbConfig);
    if (problems.length > 0) {
      await vscode.window.showErrorMessage(problems.join(" "));
      return undefined;
    }
    try {
      if (await ensureSimulator()) {
        await launch(folder, config as VhbConfig & vscode.DebugConfiguration);
      }
    } catch (error) {
      await vscode.window.showErrorMessage(String(error instanceof Error ? error.message : error));
    }
    return undefined; // the Cortex-Debug session we started does the debugging
  }
}

function stopSimulator(id: string): void {
  simulators.get(id)?.kill();
  simulators.delete(id);
}

export function activate(context: vscode.ExtensionContext): void {
  context.subscriptions.push(
    vscode.debug.registerDebugConfigurationProvider(DEBUG_TYPE, new Provider()),
    vscode.debug.onDidTerminateDebugSession((session) => {
      const id = session.configuration[SIMULATOR_ID];
      if (typeof id === "string") {
        stopSimulator(id);
      }
    }),
    vscode.commands.registerCommand("virtualHardwareBoard.installSimulator", installSimulator),
    vscode.commands.registerCommand("virtualHardwareBoard.showOutput", () => output.show()),
    output,
  );
}

export function deactivate(): void {
  [...simulators.keys()].forEach(stopSimulator);
}
