/* Sends a greeting over UART0, then repeats it. The simulator prints it in its terminal. */

#include "tm4c.h"

static void uart_put(char c)
{
    while (UART0_FR_R & UART_FR_TXFF) {
    }
    UART0_DR_R = (uint32_t)c;
}

static void uart_puts(const char *text)
{
    while (*text != '\0') {
        uart_put(*text++);
    }
}

int main(void)
{
    SYSCTL_RCGCUART_R |= 1U;  /* clock for UART0 */
    while (1) {
        uart_puts("Hello, UART\r\n");
    }
}
