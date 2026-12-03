`timescale 1ns/1ps

// Compare the 50 MHz fine-edge mode on every hardware tick, across frame commits.
module trim_tb;
    reg clk = 0;
    always #10 clk = ~clk;
    reg rst = 1;
    reg [575:0] duty = 0;
    reg [63:0] enable = 0;
    reg [575:0] latched_duty;
    reg [63:0] latched_enable;
    wire [63:0] pwm [0:3];
    genvar setting;
    generate for(setting=0; setting<=3; setting=setting+1) begin
        array8_display_trim #(.ROW_STAGGER(1),.TICKS_PER_SLOT(50),.MIN_EXTRA_TICKS(setting))
            dut(clk,rst,duty,enable,pwm[setting]);
    end endgenerate
    integer frame, t, k, kind, code, lslot, duration, delta;
    integer checked = 0;
    reg [63:0] expected;
    initial begin
        @(posedge clk); #1;
        for(frame=0;frame<3;frame=frame+1) begin
            @(negedge clk);
            for(k=0;k<64;k=k+1) begin
                kind=(k+frame)%7;
                case(kind)
                    0:code=0;
                    1:code=1;
                    2:code=2;
                    3:code=128;
                    4:code=255;
                    5:code=256;
                    6:code=511;
                endcase
                duty[9*k +: 9]=code;
                enable[k]=((k+frame)%11!=0);
            end
            latched_enable=enable;latched_duty=duty;rst=0;
            for(t=0;t<12800;t=t+1) begin
                @(posedge clk); #1;
                for(delta=0;delta<=3;delta=delta+1) begin
                    for(k=0;k<64;k=k+1) begin
                        code=latched_duty[k*9 +: 9];
                        duration=(code>256 ? 256 : code)*50 + (code==1 ? delta : 0);
                        lslot=(t+12800-1600*(k/8))%12800;
                        expected[k]=latched_enable[k] && (lslot<duration);
                    end
                    if(pwm[delta]!==expected)
                        $fatal(1,"frame %d tick %d delta %d actual %h expected %h",frame,t,delta,pwm[delta],expected);
                    checked=checked+64;
                end
                if(t==83) begin
                    @(negedge clk);duty=~duty;enable=~enable;
                end
            end
        end
        @(negedge clk);rst=1;@(posedge clk);#1;
        if((pwm[0]|pwm[1]|pwm[2]|pwm[3])!==0) $fatal(1,"reset");
        $display("PASS %0d pixel-tick comparisons, 20 ns/clock, 3 frames, extensions 0/20/40/60 ns",checked);
        $finish;
    end
endmodule

// Compare the optional RTL at its default clock ratio with the unchanged project RTL.
// Eight frames cover every possible 9-bit command and both global and row-staggered modes.
module compat_tb;
    reg clk=0;
    always #500 clk=~clk;
    reg rst=1;
    reg [575:0] duty=0;
    reg [63:0] enable=0;
    wire [63:0] reference [0:1], candidate [0:1];
    genvar mode;
    generate for (mode=0; mode<=1; mode=mode+1) begin : variants
        array8_display #(.ROW_STAGGER(mode)) baseline(clk, rst, duty, enable, reference[mode]);
        array8_display_trim #(.ROW_STAGGER(mode)) compatible(clk, rst, duty, enable, candidate[mode]);
    end endgenerate
    integer frame, slot, i, m, checks=0;
    task compare_outputs;
        begin
            for (m=0; m<=1; m=m+1) begin
                if ((^candidate[m])===1'bx || candidate[m]!==reference[m])
                    $fatal(1,"compat frame %0d slot %0d mode %0d expected %h actual %h",frame,slot,m,reference[m],candidate[m]);
                checks=checks+64;
            end
        end
    endtask
    initial begin
        @(posedge clk); #1; compare_outputs;
        for(frame=0;frame<16;frame=frame+1) begin
            @(negedge clk);
            for(i=0;i<64;i=i+1) begin
                duty[9*i +: 9]=(frame%8)*64+i;
                enable[i]=(frame<8 || ((i+frame)%3!=0));
            end
            rst=0;
            for(slot=0;slot<256;slot=slot+1) begin
                @(posedge clk); #1; compare_outputs;
                if (slot==123) begin
                    @(negedge clk); duty=~duty; enable=~enable;
                end
            end
        end
        @(negedge clk); rst=1; @(posedge clk); #1; compare_outputs;
        $display("PASS %0d default-equivalence pixel-clock comparisons, 16 frames, all 512 command values, sync and stagger",checks);
        $finish;
    end
endmodule
