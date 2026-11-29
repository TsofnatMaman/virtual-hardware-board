import * as assert from "node:assert/strict";
import * as net from "net";
import { test } from "node:test";

import {
  BOARDS,
  cortexDebugConfig,
  defaultPython,
  isPortOpen,
  simulatorCommand,
  validate,
  waitForPort,
} from "../src/simulator";

const GOOD = { board: "tm4c123", program: "/w/build/app.elf" };

function listen(): Promise<net.Server> {
  return new Promise((resolve) => {
    const server = net.createServer();
    server.listen(0, "127.0.0.1", () => resolve(server));
  });
}

function portOf(server: net.Server): number {
  return (server.address() as net.AddressInfo).port;
}

test("a complete configuration has no problems", () => {
  assert.deepEqual(validate(GOOD), []);
});

test("every missing or wrong field is reported", () => {
  const problems = validate({ board: "nope", gdbPort: 70000 });
  assert.equal(problems.length, 3);
  assert.match(problems[0], /tm4c123, stm32f4, stm32c031/);
  assert.match(problems[1], /program/);
  assert.match(problems[2], /gdbPort/);
});

test("the window and GDB server start with --gdb-port", () => {
  const { command, args } = simulatorCommand("py", { ...GOOD, gdbPort: 4444 });
  assert.equal(command, "py");
  assert.deepEqual(args, ["-u", "-m", "simulator_gui", "--board", "tm4c123", "--gdb-port", "4444"]);
});

test("headless starts the GDB-only server on the default port", () => {
  const { args } = simulatorCommand("py", { ...GOOD, board: "stm32f4", headless: true });
  assert.deepEqual(args, ["-u", "-m", "simulator.debug", "--board", "stm32f4", "--port", "3333"]);
});

test("Cortex-Debug connects to the simulator and downloads the program", () => {
  const config = cortexDebugConfig({ ...GOOD, board: "stm32c031" }, "n", "/w");
  assert.equal(config.type, "cortex-debug");
  assert.equal(config.servertype, "external");
  assert.equal(config.gdbTarget, "127.0.0.1:3333");
  assert.equal(config.executable, "/w/build/app.elf");
  assert.equal(config.device, BOARDS.stm32c031.device);
  assert.equal(config.runToEntryPoint, "main");
  assert.deepEqual(config.overrideLaunchCommands, [
    "-target-download",
    'interpreter-exec console "monitor reset"',
  ]);
});

test("an empty runToEntryPoint means do not stop at a function", () => {
  const config = cortexDebugConfig({ ...GOOD, runToEntryPoint: "" }, "n", "/w");
  assert.equal("runToEntryPoint" in config, false);
});

test("a listening port is open, a closed one is not", async () => {
  const server = await listen();
  const port = portOf(server);
  assert.equal(await isPortOpen(port), true);
  server.close();
  await new Promise((resolve) => setTimeout(resolve, 50));
  assert.equal(await isPortOpen(port), false);
});

test("waiting returns as soon as the port opens", async () => {
  const probe = await listen();
  const port = portOf(probe);
  probe.close();
  await new Promise((resolve) => setTimeout(resolve, 50));
  const late = net.createServer();
  setTimeout(() => late.listen(port, "127.0.0.1"), 300);
  await waitForPort(port, 5000);
  late.close();
});

test("waiting gives up after the timeout", async () => {
  const probe = await listen();
  const port = portOf(probe);
  probe.close();
  await new Promise((resolve) => setTimeout(resolve, 50));
  await assert.rejects(waitForPort(port, 400), /did not open port/);
});

test("waiting stops at once when the simulator has exited", async () => {
  const probe = await listen();
  const port = portOf(probe);
  probe.close();
  await new Promise((resolve) => setTimeout(resolve, 50));
  await assert.rejects(waitForPort(port, 5000, () => true), /stopped before/);
});

test("Windows uses python, the others python3", () => {
  assert.equal(defaultPython("win32"), "python");
  assert.equal(defaultPython("linux"), "python3");
});
