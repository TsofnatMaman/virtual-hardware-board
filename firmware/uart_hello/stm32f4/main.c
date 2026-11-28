/* Sends a greeting over USART1, then repeats it. The simulator prints it in its terminal. */

#include "stm32f4.h"

static void uart_put(char c)
{
    while ((USART1_SR_R & USART_SR_TXE) == 0U) {
    }
    USART1_DR_R = (unsigned int)c;
}

static void uart_puts(const char *text)
{
    while (*text != '\0') {
        uart_put(*text++);
    }
}

int main(void)
{
    RCC_APB2ENR_R |= RCC_APB2ENR_USART1EN;
    while (1) {
        uart_puts("Hello, UART\r\n");
    }
}
