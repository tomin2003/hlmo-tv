/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <stdio.h>
#include <stdlib.h>

int main(int argc,char **argv)
{
    if (argc!=2) { fprintf(stderr,"usage: %s CSS_FILE\n",argv[0]); return 2; }
    FILE *in=fopen(argv[1],"rb");
    if (!in) { perror(argv[1]); return 1; }
    int failure=fputs("const keyboardCSS=\"",stdout)==EOF;
    for (int c; !failure && (c=fgetc(in))!=EOF;) {
        if (c=='"' || c=='\\') failure=putchar('\\')==EOF || putchar(c)==EOF;
        else if (c<32) failure=printf("\\u%04x",(unsigned)c)<0;
        else failure=putchar(c)==EOF;
    }
    if (ferror(in)) failure=1;
    if (fclose(in)!=0) failure=1;
    if (!failure && (puts("\";")==EOF || fflush(stdout)==EOF)) failure=1;
    return failure?1:0;
}
