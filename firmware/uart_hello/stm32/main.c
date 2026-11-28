/* Sends a greeting over USART1, then repeats it. The simulator prints it in its terminal. */

#include "stm32c031.h"

static void uart_put(char c)
{
    while ((USART1_ISR_R & USART_ISR_TXE) == 0U) {
    }
    USART1_TDR_R = (unsigned int)c;
}

static void uart_puts(const char *text)
{
    while (*text != '\0') {
        uart_put(*text++);
    }
}

int main(void)
{
    RCC_APBENR2_R |= RCC_APBENR2_USART1EN;
    while (1) {
        uart_puts("Hello, UART\r\n");
    }
}
