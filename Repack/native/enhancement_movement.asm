EXTERN enhancement_advance_exploration:PROC
EXTERN enhancement_original_movement:QWORD
PUBLIC enhancement_movement_entry

.code
enhancement_movement_entry PROC
    ; This detour is inside the simulation function. Restore volatile
    ; registers and flags before running its displaced native instructions.
    pushfq
    push rax
    push rcx
    push rdx
    push r8
    push r9
    push r10
    push r11
    sub rsp, 80h
    movdqu xmmword ptr [rsp + 20h], xmm0
    movdqu xmmword ptr [rsp + 30h], xmm1
    movdqu xmmword ptr [rsp + 40h], xmm2
    movdqu xmmword ptr [rsp + 50h], xmm3
    movdqu xmmword ptr [rsp + 60h], xmm4
    movdqu xmmword ptr [rsp + 70h], xmm5
    call enhancement_advance_exploration
    movdqu xmm0, xmmword ptr [rsp + 20h]
    movdqu xmm1, xmmword ptr [rsp + 30h]
    movdqu xmm2, xmmword ptr [rsp + 40h]
    movdqu xmm3, xmmword ptr [rsp + 50h]
    movdqu xmm4, xmmword ptr [rsp + 60h]
    movdqu xmm5, xmmword ptr [rsp + 70h]
    add rsp, 80h
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdx
    pop rcx
    pop rax
    popfq
    jmp qword ptr [enhancement_original_movement]
enhancement_movement_entry ENDP
END
