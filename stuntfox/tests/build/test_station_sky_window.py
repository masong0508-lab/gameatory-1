"""Compare the actual station window dispatcher against a pixel oracle.

The packed v3 run format is unchanged; test both old row starts and the
new ROM-only index. Host drawing stubs isolate the selection and clipping
logic from the GBA-specific halfword/word VRAM stores.
"""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[2] / 'src'


def function(source, signature):
    start = source.index(signature)
    end, depth = source.index('{', start) + 1, 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


HARNESS = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
SKY_TYPE
static u32 storage[512];
#define st_blob ((u8 *)storage)
static struct { u32 off_sky; } head;
static const typeof(head) *st_head(void) { return &head; }
static struct { int map; } s2f;
enum { W = 96, H = 6, ROW = 240, PAGE = ROW*160, PAD = 512 };
static u8 screen[PAGE+2*PAD], expected[PAGE+2*PAD];
static u8 source[H][W];
static u8 *r_target(void) { return screen + PAD; }

static void st_fill(int x,int y,int w,int h,int index) {
    for(int i=0;i<h;i++) memset(r_target()+(y+i)*ROW+x,index,w);
}
static void span(u8 *p,u8 *q,u32 c) {
    if(q<=p || p<r_target() || q>r_target()+PAGE) abort();
    memset(p,(u8)c,(size_t)(q-p));
}
SKY_ROW
SKY_DRAW

static void fixture(int indexed) {
    StSky *sk=(StSky *)st_blob;
    *sk=(StSky){W,H,0,2,indexed?3:0,20,256,1024};
    u16 *rows=(u16 *)(st_blob+sk->off_row);
    u16 *runs=(u16 *)(st_blob+sk->off_run);
    u8 *colors=st_blob+sk->off_col;
    for(int k=0;k<32;k++) colors[k]=k+10;
    int n=0;
    memset(source,0,sizeof source);
    for(int y=0;y<H;y++) {
        rows[y]=n;
        /* Include empty rows, runs crossing both bucket boundaries,
           short one-pixel runs, and holes at exact boundaries. */
        for(int x=0;x<W;x++) {
            int s=0;
            if(y==1 && x>=27 && x<40) s=1;
            if(y==2 && x>=64 && x<96) s=2;
            if(y==3 && x%7==0) s=3;
            if(y==4 && x>=2 && x<95) s=4;
            if(y==5 && x%3!=0) s=5+(x%2);
            source[y][x]=s;
        }
        for(int x=0;x<W;) {
            int s=source[y][x], a=x++;
            while(x<W && source[y][x]==s) x++;
            if(s) { runs[2*n]=a; runs[2*n+1]=(x-a)|(s<<12); n++; }
        }
        if(indexed) for(int k=0;k<3;k++){
            int j=rows[y];
            while(j<n && runs[2*j]+(runs[2*j+1]&0xfff)<=k*32) j++;
            rows[H+1+y*3+k]=j;
        }
    }
    rows[H]=n;
}

static void one(int x0,int x1,int y0,int y1,int ox,int oy,int map) {
    memset(screen,0xa5,sizeof screen);
    memset(expected,0xa5,sizeof expected);
    s2f.map=map;
    int tab=map<1?map:1;
    for(int y=y0;y<y1;y++) for(int x=x0;x<x1;x++){
        int sx=x+ox,sy=y+oy;
        int slot=sx>=0 && sx<W && sy>=0 && sy<H?source[sy][sx]:0;
        expected[PAD+y*ROW+x]=10+16*tab+slot;
    }
    st_sky(x0,y0,x1,y1,ox,oy);
    if(memcmp(screen,expected,sizeof screen)) {
        fprintf(stderr,"window %d..%d %d..%d offset %d,%d map %d differs\n",x0,x1,y0,y1,ox,oy,map);
        exit(1);
    }
}

int main(void) {
    unsigned count=0;
    for(int indexed=0;indexed<=1;indexed++){
        fixture(indexed);
        for(int ox=-40;ox<=110;ox++)
            for(int oy=-3;oy<=H+1;oy++)
                for(int k=0;k<4;k++){
                    int x0=4*k,x1=x0+4*(k+1);
                    one(x0,x1,0,8,ox,oy,k%2);
                    count++;
                }
        one(0,240,0,160,-12,-2,0);
        one(0,240,0,160,32,0,99);
        one(20,220,2,25,65,0,1);
        count+=3;
    }
    printf("%u legacy/indexed windows match the pixel oracle\n",count);
    return 0;
}
'''


class StationSkyWindowTests(unittest.TestCase):
    def test_indexed_and_legacy_windows_match_pixels(self):
        src = (SRC / 'stationart.c').read_text()
        header = (SRC / 'station.h').read_text()
        record = re.search(r'typedef struct \{[^{}]*\} StSky;', header).group()
        code = HARNESS.replace('SKY_TYPE', record).replace(
            'SKY_ROW', function(src, 'static void sky_row(')).replace(
            'SKY_DRAW', function(src, 'void st_sky('))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'window.c'
            binary = Path(directory) / 'window'
            path.write_text(code)
            subprocess.run([os.environ.get('HOSTCC', 'cc'), '-std=gnu11', '-O2',
                            '-Wall', '-Wextra', str(path), '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True, timeout=30)
