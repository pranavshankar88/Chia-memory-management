// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Design implementation internals
// See Vtoy_alu_tb.h for the primary calling header

#include "Vtoy_alu_tb__pch.h"
#include "Vtoy_alu_tb___024root.h"

VlCoroutine Vtoy_alu_tb___024root___eval_initial__TOP__Vtiming__0(Vtoy_alu_tb___024root* vlSelf);

void Vtoy_alu_tb___024root___eval_initial(Vtoy_alu_tb___024root* vlSelf) {
    (void)vlSelf;  // Prevent unused variable warning
    Vtoy_alu_tb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vtoy_alu_tb___024root___eval_initial\n"); );
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    Vtoy_alu_tb___024root___eval_initial__TOP__Vtiming__0(vlSelf);
}

VL_INLINE_OPT VlCoroutine Vtoy_alu_tb___024root___eval_initial__TOP__Vtiming__0(Vtoy_alu_tb___024root* vlSelf) {
    (void)vlSelf;  // Prevent unused variable warning
    Vtoy_alu_tb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vtoy_alu_tb___024root___eval_initial__TOP__Vtiming__0\n"); );
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Init
    IData/*31:0*/ toy_alu_tb__DOT__failures;
    toy_alu_tb__DOT__failures = 0;
    SData/*8:0*/ __Vtask_toy_alu_tb__DOT__check__0__expected;
    __Vtask_toy_alu_tb__DOT__check__0__expected = 0;
    CData/*7:0*/ __Vtask_toy_alu_tb__DOT__check__1__lhs;
    __Vtask_toy_alu_tb__DOT__check__1__lhs = 0;
    CData/*7:0*/ __Vtask_toy_alu_tb__DOT__check__1__rhs;
    __Vtask_toy_alu_tb__DOT__check__1__rhs = 0;
    CData/*1:0*/ __Vtask_toy_alu_tb__DOT__check__1__operation;
    __Vtask_toy_alu_tb__DOT__check__1__operation = 0;
    SData/*8:0*/ __Vtask_toy_alu_tb__DOT__check__1__expected;
    __Vtask_toy_alu_tb__DOT__check__1__expected = 0;
    CData/*7:0*/ __Vtask_toy_alu_tb__DOT__check__2__lhs;
    __Vtask_toy_alu_tb__DOT__check__2__lhs = 0;
    CData/*7:0*/ __Vtask_toy_alu_tb__DOT__check__2__rhs;
    __Vtask_toy_alu_tb__DOT__check__2__rhs = 0;
    CData/*1:0*/ __Vtask_toy_alu_tb__DOT__check__2__operation;
    __Vtask_toy_alu_tb__DOT__check__2__operation = 0;
    SData/*8:0*/ __Vtask_toy_alu_tb__DOT__check__2__expected;
    __Vtask_toy_alu_tb__DOT__check__2__expected = 0;
    CData/*7:0*/ __Vtask_toy_alu_tb__DOT__check__3__lhs;
    __Vtask_toy_alu_tb__DOT__check__3__lhs = 0;
    CData/*7:0*/ __Vtask_toy_alu_tb__DOT__check__3__rhs;
    __Vtask_toy_alu_tb__DOT__check__3__rhs = 0;
    CData/*1:0*/ __Vtask_toy_alu_tb__DOT__check__3__operation;
    __Vtask_toy_alu_tb__DOT__check__3__operation = 0;
    SData/*8:0*/ __Vtask_toy_alu_tb__DOT__check__3__expected;
    __Vtask_toy_alu_tb__DOT__check__3__expected = 0;
    CData/*7:0*/ __Vtask_toy_alu_tb__DOT__check__4__lhs;
    __Vtask_toy_alu_tb__DOT__check__4__lhs = 0;
    CData/*7:0*/ __Vtask_toy_alu_tb__DOT__check__4__rhs;
    __Vtask_toy_alu_tb__DOT__check__4__rhs = 0;
    CData/*1:0*/ __Vtask_toy_alu_tb__DOT__check__4__operation;
    __Vtask_toy_alu_tb__DOT__check__4__operation = 0;
    SData/*8:0*/ __Vtask_toy_alu_tb__DOT__check__4__expected;
    __Vtask_toy_alu_tb__DOT__check__4__expected = 0;
    // Body
    toy_alu_tb__DOT__failures = 0U;
    __Vtask_toy_alu_tb__DOT__check__0__expected = 0xcU;
    vlSelfRef.toy_alu_tb__DOT__a = 7U;
    vlSelfRef.toy_alu_tb__DOT__b = 5U;
    vlSelfRef.toy_alu_tb__DOT__op = 0U;
    co_await vlSelfRef.__VdlySched.delay(1ULL, nullptr, 
                                         "/home/pranav/is/chia/toy_design/toy_alu_tb.sv", 
                                         16);
    if (VL_UNLIKELY(((IData)(vlSelfRef.toy_alu_tb__DOT__y) 
                     != (IData)(__Vtask_toy_alu_tb__DOT__check__0__expected)))) {
        VL_WRITEF_NX("FAIL a=%0# b=%0# op=%0# got=%0# expected=%0#\n",0,
                     8,vlSelfRef.toy_alu_tb__DOT__a,
                     8,(IData)(vlSelfRef.toy_alu_tb__DOT__b),
                     2,vlSelfRef.toy_alu_tb__DOT__op,
                     9,(IData)(vlSelfRef.toy_alu_tb__DOT__y),
                     9,__Vtask_toy_alu_tb__DOT__check__0__expected);
        toy_alu_tb__DOT__failures = ((IData)(1U) + toy_alu_tb__DOT__failures);
    }
    __Vtask_toy_alu_tb__DOT__check__1__expected = 2U;
    __Vtask_toy_alu_tb__DOT__check__1__operation = 1U;
    __Vtask_toy_alu_tb__DOT__check__1__rhs = 5U;
    __Vtask_toy_alu_tb__DOT__check__1__lhs = 7U;
    vlSelfRef.toy_alu_tb__DOT__a = __Vtask_toy_alu_tb__DOT__check__1__lhs;
    vlSelfRef.toy_alu_tb__DOT__b = __Vtask_toy_alu_tb__DOT__check__1__rhs;
    vlSelfRef.toy_alu_tb__DOT__op = __Vtask_toy_alu_tb__DOT__check__1__operation;
    co_await vlSelfRef.__VdlySched.delay(1ULL, nullptr, 
                                         "/home/pranav/is/chia/toy_design/toy_alu_tb.sv", 
                                         16);
    if (VL_UNLIKELY(((IData)(vlSelfRef.toy_alu_tb__DOT__y) 
                     != (IData)(__Vtask_toy_alu_tb__DOT__check__1__expected)))) {
        VL_WRITEF_NX("FAIL a=%0# b=%0# op=%0# got=%0# expected=%0#\n",0,
                     8,vlSelfRef.toy_alu_tb__DOT__a,
                     8,(IData)(vlSelfRef.toy_alu_tb__DOT__b),
                     2,vlSelfRef.toy_alu_tb__DOT__op,
                     9,(IData)(vlSelfRef.toy_alu_tb__DOT__y),
                     9,__Vtask_toy_alu_tb__DOT__check__1__expected);
        toy_alu_tb__DOT__failures = ((IData)(1U) + toy_alu_tb__DOT__failures);
    }
    __Vtask_toy_alu_tb__DOT__check__2__expected = 0xa5U;
    __Vtask_toy_alu_tb__DOT__check__2__operation = 2U;
    __Vtask_toy_alu_tb__DOT__check__2__rhs = 0xfU;
    __Vtask_toy_alu_tb__DOT__check__2__lhs = 0xaaU;
    vlSelfRef.toy_alu_tb__DOT__a = __Vtask_toy_alu_tb__DOT__check__2__lhs;
    vlSelfRef.toy_alu_tb__DOT__b = __Vtask_toy_alu_tb__DOT__check__2__rhs;
    vlSelfRef.toy_alu_tb__DOT__op = __Vtask_toy_alu_tb__DOT__check__2__operation;
    co_await vlSelfRef.__VdlySched.delay(1ULL, nullptr, 
                                         "/home/pranav/is/chia/toy_design/toy_alu_tb.sv", 
                                         16);
    if (VL_UNLIKELY(((IData)(vlSelfRef.toy_alu_tb__DOT__y) 
                     != (IData)(__Vtask_toy_alu_tb__DOT__check__2__expected)))) {
        VL_WRITEF_NX("FAIL a=%0# b=%0# op=%0# got=%0# expected=%0#\n",0,
                     8,vlSelfRef.toy_alu_tb__DOT__a,
                     8,(IData)(vlSelfRef.toy_alu_tb__DOT__b),
                     2,vlSelfRef.toy_alu_tb__DOT__op,
                     9,(IData)(vlSelfRef.toy_alu_tb__DOT__y),
                     9,__Vtask_toy_alu_tb__DOT__check__2__expected);
        toy_alu_tb__DOT__failures = ((IData)(1U) + toy_alu_tb__DOT__failures);
    }
    __Vtask_toy_alu_tb__DOT__check__3__expected = 0xaU;
    __Vtask_toy_alu_tb__DOT__check__3__operation = 3U;
    __Vtask_toy_alu_tb__DOT__check__3__rhs = 0xfU;
    __Vtask_toy_alu_tb__DOT__check__3__lhs = 0xaaU;
    vlSelfRef.toy_alu_tb__DOT__a = __Vtask_toy_alu_tb__DOT__check__3__lhs;
    vlSelfRef.toy_alu_tb__DOT__b = __Vtask_toy_alu_tb__DOT__check__3__rhs;
    vlSelfRef.toy_alu_tb__DOT__op = __Vtask_toy_alu_tb__DOT__check__3__operation;
    co_await vlSelfRef.__VdlySched.delay(1ULL, nullptr, 
                                         "/home/pranav/is/chia/toy_design/toy_alu_tb.sv", 
                                         16);
    if (VL_UNLIKELY(((IData)(vlSelfRef.toy_alu_tb__DOT__y) 
                     != (IData)(__Vtask_toy_alu_tb__DOT__check__3__expected)))) {
        VL_WRITEF_NX("FAIL a=%0# b=%0# op=%0# got=%0# expected=%0#\n",0,
                     8,vlSelfRef.toy_alu_tb__DOT__a,
                     8,(IData)(vlSelfRef.toy_alu_tb__DOT__b),
                     2,vlSelfRef.toy_alu_tb__DOT__op,
                     9,(IData)(vlSelfRef.toy_alu_tb__DOT__y),
                     9,__Vtask_toy_alu_tb__DOT__check__3__expected);
        toy_alu_tb__DOT__failures = ((IData)(1U) + toy_alu_tb__DOT__failures);
    }
    __Vtask_toy_alu_tb__DOT__check__4__expected = 0x100U;
    __Vtask_toy_alu_tb__DOT__check__4__operation = 0U;
    __Vtask_toy_alu_tb__DOT__check__4__rhs = 1U;
    __Vtask_toy_alu_tb__DOT__check__4__lhs = 0xffU;
    vlSelfRef.toy_alu_tb__DOT__a = __Vtask_toy_alu_tb__DOT__check__4__lhs;
    vlSelfRef.toy_alu_tb__DOT__b = __Vtask_toy_alu_tb__DOT__check__4__rhs;
    vlSelfRef.toy_alu_tb__DOT__op = __Vtask_toy_alu_tb__DOT__check__4__operation;
    co_await vlSelfRef.__VdlySched.delay(1ULL, nullptr, 
                                         "/home/pranav/is/chia/toy_design/toy_alu_tb.sv", 
                                         16);
    if (VL_UNLIKELY(((IData)(vlSelfRef.toy_alu_tb__DOT__y) 
                     != (IData)(__Vtask_toy_alu_tb__DOT__check__4__expected)))) {
        VL_WRITEF_NX("FAIL a=%0# b=%0# op=%0# got=%0# expected=%0#\n",0,
                     8,vlSelfRef.toy_alu_tb__DOT__a,
                     8,(IData)(vlSelfRef.toy_alu_tb__DOT__b),
                     2,vlSelfRef.toy_alu_tb__DOT__op,
                     9,(IData)(vlSelfRef.toy_alu_tb__DOT__y),
                     9,__Vtask_toy_alu_tb__DOT__check__4__expected);
        toy_alu_tb__DOT__failures = ((IData)(1U) + toy_alu_tb__DOT__failures);
    }
    if ((0U == toy_alu_tb__DOT__failures)) {
        VL_WRITEF_NX("PASS toy_alu 5 vectors\n",0);
    } else {
        VL_WRITEF_NX("FAIL toy_alu failures=%0d\n",0,
                     32,toy_alu_tb__DOT__failures);
    }
    VL_FINISH_MT("/home/pranav/is/chia/toy_design/toy_alu_tb.sv", 34, "");
}

void Vtoy_alu_tb___024root___act_sequent__TOP__0(Vtoy_alu_tb___024root* vlSelf);

void Vtoy_alu_tb___024root___eval_act(Vtoy_alu_tb___024root* vlSelf) {
    (void)vlSelf;  // Prevent unused variable warning
    Vtoy_alu_tb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vtoy_alu_tb___024root___eval_act\n"); );
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    if ((1ULL & vlSelfRef.__VactTriggered.word(0U))) {
        Vtoy_alu_tb___024root___act_sequent__TOP__0(vlSelf);
    }
}

VL_INLINE_OPT void Vtoy_alu_tb___024root___act_sequent__TOP__0(Vtoy_alu_tb___024root* vlSelf) {
    (void)vlSelf;  // Prevent unused variable warning
    Vtoy_alu_tb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vtoy_alu_tb___024root___act_sequent__TOP__0\n"); );
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    vlSelfRef.toy_alu_tb__DOT__y = (0x1ffU & ((0U == (IData)(vlSelfRef.toy_alu_tb__DOT__op))
                                               ? ((IData)(vlSelfRef.toy_alu_tb__DOT__a) 
                                                  + (IData)(vlSelfRef.toy_alu_tb__DOT__b))
                                               : ((1U 
                                                   == (IData)(vlSelfRef.toy_alu_tb__DOT__op))
                                                   ? 
                                                  ((IData)(vlSelfRef.toy_alu_tb__DOT__a) 
                                                   - (IData)(vlSelfRef.toy_alu_tb__DOT__b))
                                                   : 
                                                  ((2U 
                                                    == (IData)(vlSelfRef.toy_alu_tb__DOT__op))
                                                    ? 
                                                   ((IData)(vlSelfRef.toy_alu_tb__DOT__a) 
                                                    ^ (IData)(vlSelfRef.toy_alu_tb__DOT__b))
                                                    : 
                                                   ((IData)(vlSelfRef.toy_alu_tb__DOT__a) 
                                                    & (IData)(vlSelfRef.toy_alu_tb__DOT__b))))));
}

void Vtoy_alu_tb___024root___eval_nba(Vtoy_alu_tb___024root* vlSelf) {
    (void)vlSelf;  // Prevent unused variable warning
    Vtoy_alu_tb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vtoy_alu_tb___024root___eval_nba\n"); );
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    if ((1ULL & vlSelfRef.__VnbaTriggered.word(0U))) {
        Vtoy_alu_tb___024root___act_sequent__TOP__0(vlSelf);
    }
}

void Vtoy_alu_tb___024root___timing_resume(Vtoy_alu_tb___024root* vlSelf) {
    (void)vlSelf;  // Prevent unused variable warning
    Vtoy_alu_tb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vtoy_alu_tb___024root___timing_resume\n"); );
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    if ((1ULL & vlSelfRef.__VactTriggered.word(0U))) {
        vlSelfRef.__VdlySched.resume();
    }
}

void Vtoy_alu_tb___024root___eval_triggers__act(Vtoy_alu_tb___024root* vlSelf);

bool Vtoy_alu_tb___024root___eval_phase__act(Vtoy_alu_tb___024root* vlSelf) {
    (void)vlSelf;  // Prevent unused variable warning
    Vtoy_alu_tb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vtoy_alu_tb___024root___eval_phase__act\n"); );
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Init
    VlTriggerVec<1> __VpreTriggered;
    CData/*0:0*/ __VactExecute;
    // Body
    Vtoy_alu_tb___024root___eval_triggers__act(vlSelf);
    __VactExecute = vlSelfRef.__VactTriggered.any();
    if (__VactExecute) {
        __VpreTriggered.andNot(vlSelfRef.__VactTriggered, vlSelfRef.__VnbaTriggered);
        vlSelfRef.__VnbaTriggered.thisOr(vlSelfRef.__VactTriggered);
        Vtoy_alu_tb___024root___timing_resume(vlSelf);
        Vtoy_alu_tb___024root___eval_act(vlSelf);
    }
    return (__VactExecute);
}

bool Vtoy_alu_tb___024root___eval_phase__nba(Vtoy_alu_tb___024root* vlSelf) {
    (void)vlSelf;  // Prevent unused variable warning
    Vtoy_alu_tb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vtoy_alu_tb___024root___eval_phase__nba\n"); );
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Init
    CData/*0:0*/ __VnbaExecute;
    // Body
    __VnbaExecute = vlSelfRef.__VnbaTriggered.any();
    if (__VnbaExecute) {
        Vtoy_alu_tb___024root___eval_nba(vlSelf);
        vlSelfRef.__VnbaTriggered.clear();
    }
    return (__VnbaExecute);
}

#ifdef VL_DEBUG
VL_ATTR_COLD void Vtoy_alu_tb___024root___dump_triggers__nba(Vtoy_alu_tb___024root* vlSelf);
#endif  // VL_DEBUG
#ifdef VL_DEBUG
VL_ATTR_COLD void Vtoy_alu_tb___024root___dump_triggers__act(Vtoy_alu_tb___024root* vlSelf);
#endif  // VL_DEBUG

void Vtoy_alu_tb___024root___eval(Vtoy_alu_tb___024root* vlSelf) {
    (void)vlSelf;  // Prevent unused variable warning
    Vtoy_alu_tb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vtoy_alu_tb___024root___eval\n"); );
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Init
    IData/*31:0*/ __VnbaIterCount;
    CData/*0:0*/ __VnbaContinue;
    // Body
    __VnbaIterCount = 0U;
    __VnbaContinue = 1U;
    while (__VnbaContinue) {
        if (VL_UNLIKELY((0x64U < __VnbaIterCount))) {
#ifdef VL_DEBUG
            Vtoy_alu_tb___024root___dump_triggers__nba(vlSelf);
#endif
            VL_FATAL_MT("/home/pranav/is/chia/toy_design/toy_alu_tb.sv", 1, "", "NBA region did not converge.");
        }
        __VnbaIterCount = ((IData)(1U) + __VnbaIterCount);
        __VnbaContinue = 0U;
        vlSelfRef.__VactIterCount = 0U;
        vlSelfRef.__VactContinue = 1U;
        while (vlSelfRef.__VactContinue) {
            if (VL_UNLIKELY((0x64U < vlSelfRef.__VactIterCount))) {
#ifdef VL_DEBUG
                Vtoy_alu_tb___024root___dump_triggers__act(vlSelf);
#endif
                VL_FATAL_MT("/home/pranav/is/chia/toy_design/toy_alu_tb.sv", 1, "", "Active region did not converge.");
            }
            vlSelfRef.__VactIterCount = ((IData)(1U) 
                                         + vlSelfRef.__VactIterCount);
            vlSelfRef.__VactContinue = 0U;
            if (Vtoy_alu_tb___024root___eval_phase__act(vlSelf)) {
                vlSelfRef.__VactContinue = 1U;
            }
        }
        if (Vtoy_alu_tb___024root___eval_phase__nba(vlSelf)) {
            __VnbaContinue = 1U;
        }
    }
}

#ifdef VL_DEBUG
void Vtoy_alu_tb___024root___eval_debug_assertions(Vtoy_alu_tb___024root* vlSelf) {
    (void)vlSelf;  // Prevent unused variable warning
    Vtoy_alu_tb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vtoy_alu_tb___024root___eval_debug_assertions\n"); );
    auto& vlSelfRef = std::ref(*vlSelf).get();
}
#endif  // VL_DEBUG
