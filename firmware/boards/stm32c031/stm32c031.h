//=================================================================
// This header file for STM32C031 MCU contains only the facilities
// used in the projects for the "Modern Embedded Programming" video
// course. This file is NOT intended to be complete.
//==================================================================

#ifndef STM32C031_H__
#define STM32C031_H__

#define RCC_IOPENR_R    (*((unsigned int *)0x40021034U))

#define GPIOA_MODER_R   (*((unsigned int *)0x50000000U))
#define GPIOA_BSRR_R    (*((unsigned int *)0x50000018U))
#define GPIOA_OTYPER_R  (*((unsigned int *)0x50000004U))
#define GPIOA_OSPEEDR_R (*((unsigned int *)0x50000008U))
#define GPIOA_PUPDR_R   (*((unsigned int *)0x5000000CU))

// USART1: clock enable, status (ISR) and transmit data (TDR) registers
#define RCC_APBENR2_R   (*((unsigned int *)0x40021040U))
#define USART1_ISR_R    (*((unsigned int *)0x4001381CU))
#define USART1_TDR_R    (*((unsigned int *)0x40013828U))

#define RCC_APBENR2_USART1EN  (1U << 14U)
#define USART_ISR_TXE         (1U << 7U)  // transmit data register empty

#endif // STM32C031_H__
