`timescale 1ns/1ps
module tb;
    reg clk = 0;
    always #500 clk = !clk;
    reg rst = 1;
    reg [575:0] duty;
    reg [63:0] enable;
    wire [63:0] pwm, reference, staggered;
    array8_display array(clk,rst,duty,enable,pwm);
    array8_display #(.ROW_STAGGER(1)) row_phase(clk,rst,duty,enable,staggered);
    genvar p;
    generate for (p=0;p<64;p=p+1) begin : comparison
        pixel_pwm original(clk,rst,duty[p*9+:9],enable[p],reference[p]);
    end endgenerate

    reg [639:0] frames [0:11];
    reg [639:0] requested;
    reg [63:0] expected, rotated;
    integer frame, slot, k, fd, d;
    initial begin
        $readmemh("frames.hex",frames);
        fd=$fopen("rtl-slots.csv","w");
        $fdisplay(fd,"frame,slot,pwm_hex,phase_hex");
        duty=0;enable=0;
        @(posedge clk); #1;
        if (pwm !== 0) $fatal(1,"reset");
        for(frame=0;frame<12;frame=frame+1) begin
            @(negedge clk);
            requested=frames[frame]; {enable,duty}=requested; rst=0;
            for(slot=0;slot<256;slot=slot+1) begin
                @(posedge clk); #1;
                for(k=0;k<64;k=k+1) begin
                    d=requested[k*9+:9]; if(d>256) d=256;
                    expected[k]=requested[576+k] && (slot<d);
                    rotated[k]=requested[576+k] && (((slot+256-32*(k/8))%256)<d);
                end
                if (pwm !== expected || pwm !== reference || staggered !== rotated)
                    $fatal(1,"frame %0d slot %0d",frame,slot);
                $fdisplay(fd,"%0d,%0d,%016h,%016h",frame,slot,pwm,staggered);
                if(slot==37) begin
                    @(negedge clk);
                    duty=~duty; enable=~enable;
                end
            end
        end
        @(negedge clk);rst=1;@(posedge clk);#1;
        if (pwm !== 0) $fatal(1,"final reset");
        $fclose(fd); $display("PASS 12 frames, 256 slots, 64 outputs per slot"); $finish;
    end
endmodule
