// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Symbol table internal header
//
// Internal details; most calling programs do not need this header,
// unless using verilator public meta comments.

#ifndef VERILATED_VTOY_ALU_TB__SYMS_H_
#define VERILATED_VTOY_ALU_TB__SYMS_H_  // guard

#include "verilated.h"

// INCLUDE MODEL CLASS

#include "Vtoy_alu_tb.h"

// INCLUDE MODULE CLASSES
#include "Vtoy_alu_tb___024root.h"

// SYMS CLASS (contains all model state)
class alignas(VL_CACHE_LINE_BYTES)Vtoy_alu_tb__Syms final : public VerilatedSyms {
  public:
    // INTERNAL STATE
    Vtoy_alu_tb* const __Vm_modelp;
    VlDeleter __Vm_deleter;
    bool __Vm_didInit = false;

    // MODULE INSTANCE STATE
    Vtoy_alu_tb___024root          TOP;

    // CONSTRUCTORS
    Vtoy_alu_tb__Syms(VerilatedContext* contextp, const char* namep, Vtoy_alu_tb* modelp);
    ~Vtoy_alu_tb__Syms();

    // METHODS
    const char* name() { return TOP.name(); }
};

#endif  // guard
