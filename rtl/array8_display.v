`timescale 1ns/1ps

// 64 registered PWM outputs, one 256-slot frame counter. Duty codes range
// from 0 to 256. The parallel input bus must be synchronous with clk.
module array8_display #(
    parameter ROW_STAGGER = 0,
    parameter SPLIT_ROW = 0
) (
    input  wire         clk,
    input  wire         rst,
    input  wire [575:0] duty,
    input  wire [63:0]  enable,
    output wire [63:0]  pwm
);
    reg [7:0] slot;
    wire [7:0] next_slot = slot + 8'd1;
    always @(posedge clk) begin
        if (rst)
            slot <= 8'hff;
        else
            slot <= next_slot;
    end

    genvar pixel;
    generate
        for (pixel = 0; pixel < 64; pixel = pixel + 1) begin : pixels
            // Row offsets separate rising edges by 32 slots; the stored frame still
            // commits globally at slot zero. Arithmetic wraps over 256 slots.
            // With SPLIT_ROW, the right four columns start 16 slots after the left four.
            localparam [7:0] HALF_OFFSET = SPLIT_ROW && (pixel % 8 >= 4) ? 16 : 0;
            localparam [7:0] OFFSET = ROW_STAGGER ? ((pixel / 8) * 32 + HALF_OFFSET) : 0;
            wire [7:0] local_slot = next_slot - OFFSET;
            wire [8:0] request = duty[pixel*9 +: 9];
            wire [8:0] bounded = request > 9'd256 ? 9'd256 : request;
            reg [8:0] threshold;
            reg lit;
            always @(posedge clk) begin
                if (rst) begin
                    threshold <= 9'd0;
                    lit <= 1'b0;
                end else if (slot == 8'hff) begin
                    threshold <= enable[pixel] ? bounded : 9'd0;
                    lit <= enable[pixel] && ({1'b0, local_slot} < bounded);
                end else begin
                    lit <= {1'b0, local_slot} < threshold;
                end
            end
            assign pwm[pixel] = lit;
        end
    endgenerate
endmodule
