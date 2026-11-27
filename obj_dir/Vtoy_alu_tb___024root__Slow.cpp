// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Design implementation internals
// See Vtoy_alu_tb.h for the primary calling header

#include "Vtoy_alu_tb__pch.h"
#include "Vtoy_alu_tb__Syms.h"
#include "Vtoy_alu_tb___024root.h"

void Vtoy_alu_tb___024root___ctor_var_reset(Vtoy_alu_tb___024root* vlSelf);

Vtoy_alu_tb___024root::Vtoy_alu_tb___024root(Vtoy_alu_tb__Syms* symsp, const char* v__name)
    : VerilatedModule{v__name}
    , __VdlySched{*symsp->_vm_contextp__}
    , vlSymsp{symsp}
 {
    // Reset structure values
    Vtoy_alu_tb___024root___ctor_var_reset(this);
}

void Vtoy_alu_tb___024root::__Vconfigure(bool first) {
    (void)first;  // Prevent unused variable warning
}

Vtoy_alu_tb___024root::~Vtoy_alu_tb___024root() {
}
