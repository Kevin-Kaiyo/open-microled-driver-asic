`timescale 1ns/1ps

// 64 registered PWM outputs, one 256-slot frame counter. Duty codes range
// from 0 to 256. The parallel input bus must be synchronous with clk.
// TICKS_PER_SLOT=1 preserves one slot per clock. With a faster clock, a
// minimum-code pulse can keep its falling edge MIN_EXTRA_TICKS clocks later.
// Require 0 <= MIN_EXTRA_TICKS < TICKS_PER_SLOT.
module array8_display_trim #(
    parameter ROW_STAGGER = 0,
    parameter TICKS_PER_SLOT = 1,
    parameter MIN_EXTRA_TICKS = 0
) (
    input  wire         clk,
    input  wire         rst,
    input  wire [575:0] duty,
    input  wire [63:0]  enable,
    output wire [63:0]  pwm
);
    localparam TICK_BITS = TICKS_PER_SLOT > 1 ? $clog2(TICKS_PER_SLOT) : 1;
    reg [TICK_BITS-1:0] tick;
    wire slot_start = tick == 0;
    always @(posedge clk) begin
        if (rst || tick == TICKS_PER_SLOT - 1)
            tick <= 0;
        else
            tick <= tick + 1'b1;
    end

    reg [7:0] slot;
    wire [7:0] next_slot = slot + 8'd1;
    always @(posedge clk) begin
        if (rst)
            slot <= 8'hff;
        else if (slot_start)
            slot <= next_slot;
    end

    genvar pixel;
    generate
        for (pixel = 0; pixel < 64; pixel = pixel + 1) begin : pixels
            // Row offsets separate rising edges by 32 slots; the stored frame still
            // commits globally at slot zero. Arithmetic wraps over 256 slots.
            localparam [7:0] OFFSET = ROW_STAGGER ? ((pixel/8)*32) : 0;
            wire [7:0] local_slot = next_slot - OFFSET;
            wire [8:0] request = duty[pixel*9 +: 9];
            wire [8:0] bounded = request > 9'd256 ? 9'd256 : request;
            reg [8:0] threshold;
            reg lit;
            localparam [7:0] SECOND_SLOT = OFFSET + 8'd1;
            wire extend_min = (MIN_EXTRA_TICKS != 0) && (threshold == 9'd1);
            always @(posedge clk) begin
                if (rst) begin
                    threshold <= 9'd0;
                    lit <= 1'b0;
                end else if (slot_start && slot == 8'hff) begin
                    threshold <= enable[pixel] ? bounded : 9'd0;
                    lit <= enable[pixel] && ({1'b0, local_slot} < bounded);
                end else if (slot_start) begin
                    lit <= ({1'b0, local_slot} < threshold) ||
                           (extend_min && local_slot == 8'd1);
                end else if (extend_min && slot == SECOND_SLOT && tick == MIN_EXTRA_TICKS) begin
                    lit <= 1'b0;
                end
            end
            assign pwm[pixel] = lit;
        end
    endgenerate
endmodule
