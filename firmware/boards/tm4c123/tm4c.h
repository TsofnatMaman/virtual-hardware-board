/* tm4c.h */
#ifndef TM4C_H
#define TM4C_H

// cppcheck-suppress missingIncludeSystem
#include <stdint.h>

// Base addresses and registers for Port F on TM4C123
#define SYSCTL_RCGCGPIO_R  (*((volatile uint32_t *)0x400FE608U))
#define GPIO_PORTF_DIR_R   (*((volatile uint32_t *)0x40025400U))
#define GPIO_PORTF_DEN_R   (*((volatile uint32_t *)0x4002551CU))
#define GPIO_PORTF_DATA_R  (*((volatile uint32_t *)0x400253FCU))

// UART0 (PL011): clock gate, data register, flag register
#define SYSCTL_RCGCUART_R  (*((volatile uint32_t *)0x400FE618U))
#define UART0_DR_R         (*((volatile uint32_t *)0x4000C000U))
#define UART0_FR_R         (*((volatile uint32_t *)0x4000C018U))
#define UART_FR_TXFF       (1U << 5U)  // transmit FIFO full

#endif
