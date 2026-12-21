/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "hlmo.h"
#include <stdio.h>
int main(int argc, char **argv)
{
    if (argc != 4) return 2;
    return puts(hlmo_media_decision(argv[1],argv[2],argv[3]) ? "1" : "0") == EOF;
}
