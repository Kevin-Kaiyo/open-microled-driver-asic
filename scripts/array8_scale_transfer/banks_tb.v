`timescale 1ns/1ps
module banks_tb;
    reg clk=0;
    always #500 clk=!clk;
    reg rst=1;
    reg [575:0] duty=0;
    reg [63:0] enable=0;
    wire [63:0] pwm;
    array8_display #(.ROW_STAGGER(1),.SPLIT_ROW(1)) dut(clk,rst,duty,enable,pwm);
    reg [575:0] captured;
    reg [63:0] active, expected, last;
    integer frame,slot,i,code,offset,age,checks=0,rises,max_rises,fd;
    integer high_slots [0:63];
    initial begin
        fd=$fopen("split-slots.csv","w");
        $fdisplay(fd,"frame,slot,pwm_hex");
        @(posedge clk); #1;if(pwm!==0)$fatal(1,"reset");
        for(frame=0;frame<13;frame=frame+1)begin
            @(negedge clk);rst=0;
            for(i=0;i<64;i=i+1)begin
                if(frame<8) code=64*frame+i;
                else if(frame==8||frame==11) code=0;
                else if(frame==9||frame==10) code=1;
                else code=256;
                duty[i*9+:9]=code;
                enable[i]=(frame>=8)||((i+17*frame)%13!=0);
                high_slots[i]=0;
            end
            captured=duty;active=enable;last=0;max_rises=0;
            for(slot=0;slot<256;slot=slot+1)begin
                @(posedge clk); #1;
                for(i=0;i<64;i=i+1)begin
                    code=captured[i*9+:9];if(code>256)code=256;
                    offset=32*(i/8)+16*((i%8)/4);
                    age=(slot+256-offset)%256;
                    expected[i]=active[i]&&(age<code);
                end
                if(pwm!==expected)$fatal(1,"frame %d slot %d expected %h got %h",frame,slot,expected,pwm);
                rises=0;
                for(i=0;i<64;i=i+1)begin
                    if(pwm[i])high_slots[i]=high_slots[i]+1;
                    if(pwm[i]&&!last[i])rises=rises+1;
                end
                if(rises>max_rises)max_rises=rises;
                last=pwm;checks=checks+64;
                $fdisplay(fd,"%0d,%0d,%016h",frame,slot,pwm);
                if(slot==34||slot==197)begin
                    @(negedge clk);duty=~duty;enable=~enable;
                end
            end
            for(i=0;i<64;i=i+1)begin
                code=captured[i*9+:9]; if(code>256)code=256;
                if(high_slots[i]!=(active[i]?code:0))$fatal(1,"slot integral");
            end
            if((frame==9||frame==10)&&max_rises!=4)$fatal(1,"minimum edge grouping");
            if(frame==12&&max_rises!=64)$fatal(1,"all-on image transition");
        end
        @(negedge clk);rst=1;@(posedge clk);#1;if(pwm!==0)$fatal(1,"final reset");
        $fclose(fd);$display("PASS %0d pixel-slot comparisons, all 512 input codes, mid-frame update, reset, 64 simultaneous full-on transition",checks);
        $finish;
    end
endmodule
