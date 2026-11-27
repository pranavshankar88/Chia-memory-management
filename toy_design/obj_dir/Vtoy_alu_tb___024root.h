// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Design internal header
// See Vtoy_alu_tb.h for the primary calling header

#ifndef VERILATED_VTOY_ALU_TB___024ROOT_H_
#define VERILATED_VTOY_ALU_TB___024ROOT_H_  // guard

#include "verilated.h"
#include "verilated_timing.h"


class Vtoy_alu_tb__Syms;

class alignas(VL_CACHE_LINE_BYTES) Vtoy_alu_tb___024root final : public VerilatedModule {
  public:

    // DESIGN SPECIFIC STATE
    CData/*7:0*/ toy_alu_tb__DOT__a;
    CData/*7:0*/ toy_alu_tb__DOT__b;
    CData/*1:0*/ toy_alu_tb__DOT__op;
    CData/*0:0*/ __VstlFirstIteration;
    CData/*0:0*/ __VactContinue;
    SData/*8:0*/ toy_alu_tb__DOT__y;
    IData/*31:0*/ __VactIterCount;
    VlDelayScheduler __VdlySched;
    VlTriggerVec<1> __VstlTriggered;
    VlTriggerVec<1> __VactTriggered;
    VlTriggerVec<1> __VnbaTriggered;

    // INTERNAL VARIABLES
    Vtoy_alu_tb__Syms* const vlSymsp;

    // CONSTRUCTORS
    Vtoy_alu_tb___024root(Vtoy_alu_tb__Syms* symsp, const char* v__name);
    ~Vtoy_alu_tb___024root();
    VL_UNCOPYABLE(Vtoy_alu_tb___024root);

    // INTERNAL METHODS
    void __Vconfigure(bool first);
};


#endif  // guard
