// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Model implementation (design independent parts)

#include "Vtoy_alu_tb__pch.h"

//============================================================
// Constructors

Vtoy_alu_tb::Vtoy_alu_tb(VerilatedContext* _vcontextp__, const char* _vcname__)
    : VerilatedModel{*_vcontextp__}
    , vlSymsp{new Vtoy_alu_tb__Syms(contextp(), _vcname__, this)}
    , rootp{&(vlSymsp->TOP)}
{
    // Register model with the context
    contextp()->addModel(this);
}

Vtoy_alu_tb::Vtoy_alu_tb(const char* _vcname__)
    : Vtoy_alu_tb(Verilated::threadContextp(), _vcname__)
{
}

//============================================================
// Destructor

Vtoy_alu_tb::~Vtoy_alu_tb() {
    delete vlSymsp;
}

//============================================================
// Evaluation function

#ifdef VL_DEBUG
void Vtoy_alu_tb___024root___eval_debug_assertions(Vtoy_alu_tb___024root* vlSelf);
#endif  // VL_DEBUG
void Vtoy_alu_tb___024root___eval_static(Vtoy_alu_tb___024root* vlSelf);
void Vtoy_alu_tb___024root___eval_initial(Vtoy_alu_tb___024root* vlSelf);
void Vtoy_alu_tb___024root___eval_settle(Vtoy_alu_tb___024root* vlSelf);
void Vtoy_alu_tb___024root___eval(Vtoy_alu_tb___024root* vlSelf);

void Vtoy_alu_tb::eval_step() {
    VL_DEBUG_IF(VL_DBG_MSGF("+++++TOP Evaluate Vtoy_alu_tb::eval_step\n"); );
#ifdef VL_DEBUG
    // Debug assertions
    Vtoy_alu_tb___024root___eval_debug_assertions(&(vlSymsp->TOP));
#endif  // VL_DEBUG
    vlSymsp->__Vm_deleter.deleteAll();
    if (VL_UNLIKELY(!vlSymsp->__Vm_didInit)) {
        vlSymsp->__Vm_didInit = true;
        VL_DEBUG_IF(VL_DBG_MSGF("+ Initial\n"););
        Vtoy_alu_tb___024root___eval_static(&(vlSymsp->TOP));
        Vtoy_alu_tb___024root___eval_initial(&(vlSymsp->TOP));
        Vtoy_alu_tb___024root___eval_settle(&(vlSymsp->TOP));
    }
    VL_DEBUG_IF(VL_DBG_MSGF("+ Eval\n"););
    Vtoy_alu_tb___024root___eval(&(vlSymsp->TOP));
    // Evaluate cleanup
    Verilated::endOfEval(vlSymsp->__Vm_evalMsgQp);
}

//============================================================
// Events and timing
bool Vtoy_alu_tb::eventsPending() { return !vlSymsp->TOP.__VdlySched.empty(); }

uint64_t Vtoy_alu_tb::nextTimeSlot() { return vlSymsp->TOP.__VdlySched.nextTimeSlot(); }

//============================================================
// Utilities

const char* Vtoy_alu_tb::name() const {
    return vlSymsp->name();
}

//============================================================
// Invoke final blocks

void Vtoy_alu_tb___024root___eval_final(Vtoy_alu_tb___024root* vlSelf);

VL_ATTR_COLD void Vtoy_alu_tb::final() {
    Vtoy_alu_tb___024root___eval_final(&(vlSymsp->TOP));
}

//============================================================
// Implementations of abstract methods from VerilatedModel

const char* Vtoy_alu_tb::hierName() const { return vlSymsp->name(); }
const char* Vtoy_alu_tb::modelName() const { return "Vtoy_alu_tb"; }
unsigned Vtoy_alu_tb::threads() const { return 1; }
void Vtoy_alu_tb::prepareClone() const { contextp()->prepareClone(); }
void Vtoy_alu_tb::atClone() const {
    contextp()->threadPoolpOnClone();
}
