`timescale 1ns/1ps
module gate_tb;
    reg clk = 0;
    reg rst = 1;
    reg window_ok = 0;
    wire ready;
    wire [63:0] pwm;
    array8_display_startup dut (
        .clk(clk), .rst(rst), .window_ok(window_ok),
        .duty({64{9'd1}}), .enable({64{1'b1}}), .ready(ready), .pwm(pwm)
    );
    integer stim, result, edge_us, reset_word, window_word, status;
    reg [1023:0] stimulus_file, result_file;
    initial begin
        if (!$value$plusargs("input=%s", stimulus_file) || !$value$plusargs("output=%s", result_file))
            $fatal(1, "Missing stimulus or result path");
        stim = $fopen(stimulus_file, "r");
        result = $fopen(result_file, "w");
        if (!stim || !result) $fatal(1, "Cannot open replay files");
        $fdisplay(result, "edge_us,ready,pwm_hex");
        status = $fscanf(stim, "%d %d %d", edge_us, reset_word, window_word);
        while (status == 3) begin
            rst = reset_word;
            window_ok = window_word;
            #499 clk = 1;
            #1 $fdisplay(result, "%0d,%b,%016h", edge_us, ready, pwm);
            #500 clk = 0;
            status = $fscanf(stim, "%d %d %d", edge_us, reset_word, window_word);
        end
        $fclose(stim);
        $fclose(result);
        $finish;
    end
endmodule
