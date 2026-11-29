# Virtual Hardware Board for VS Code

Debug C firmware on a **simulated Cortex-M board** from VS Code, like on real hardware.
Press **F5**: the extension starts the simulator (its window with LEDs, buttons and a UART
console, and a GDB server), then [Cortex-Debug](https://marketplace.visualstudio.com/items?itemName=marus25.cortex-debug)
connects, downloads your ELF file and stops at `main`. When you stop debugging, the simulator closes.

Boards: **TM4C123 LaunchPad**, **STM32F4 Discovery**, **STM32C031**.

## Use

1. Build your firmware to an ELF file with debug info (`-g`).
2. Add a debug configuration (Run and Debug, **Add Configuration...**, *Virtual Hardware Board*), or write it:

   ```json
   {
     "type": "virtual-hardware-board",
     "request": "launch",
     "name": "Debug on Virtual Hardware Board",
     "board": "tm4c123",
     "program": "${workspaceFolder}/build/firmware.elf"
   }
   ```

3. Press **F5**.

| Field | Meaning | Default |
|---|---|---|
| `board` | `tm4c123`, `stm32f4` or `stm32c031` | required |
| `program` | the firmware ELF file | required |
| `headless` | run without the simulator window | `false` |
| `gdbPort` | TCP port of the GDB server | `3333` |
| `runToEntryPoint` | stop here after the download (empty: do not stop) | `main` |

What the firmware sends over a UART is shown in the simulator window and in the
**Virtual Hardware Board** output panel.

## Requirements

* [Cortex-Debug](https://marketplace.visualstudio.com/items?itemName=marus25.cortex-debug) (installed with this extension)
  and an Arm GDB (`arm-none-eabi-gdb`, or set `cortex-debug.gdbPath` to `gdb-multiarch`).
* Python 3.10+ with the simulator. If it is missing, the extension offers to install it
  (`pip install`, command **Virtual Hardware Board: Install or Update the Simulator**).
  Settings: `virtualHardwareBoard.pythonPath`, `virtualHardwareBoard.installSource`.

The simulator is the [virtual-hardware-board](https://github.com/TsofnatMaman/virtual-hardware-board) project.
Keil uVision is not supported through this extension.
