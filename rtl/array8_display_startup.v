`timescale 1ns/1ps

// Display startup supervisor. The analog board supplies the window comparator output.
// rst is synchronous to the 1 MHz slot clock and must be asserted at power-up.
module array8_display_startup (
    input  wire         clk,
    input  wire         rst,
    input  wire         window_ok,
    input  wire [575:0] duty,
    input  wire [63:0]  enable,
    output reg          ready,
    output wire [63:0]  pwm
);
    (* ASYNC_REG = "TRUE" *) reg [1:0] window_sync;
    reg [1:0] good_count;

    always @(posedge clk) begin
        if (rst) begin
            window_sync <= 2'b00;
            good_count <= 2'd0;
            ready <= 1'b0;
        end else begin
            window_sync <= {window_sync[0], window_ok};
            if (!ready) begin
                if (!window_sync[1])
                    good_count <= 2'd0;
                else if (good_count == 2'd3)
                    ready <= 1'b1;
                else
                    good_count <= good_count + 1'b1;
            end
        end
    end

    // The registered ready signal releases slot zero on the following rising edge.
    array8_display #(.ROW_STAGGER(1), .SPLIT_ROW(1)) display (
        .clk(clk), .rst(rst || !ready), .duty(duty), .enable(enable), .pwm(pwm)
    );
endmodule
