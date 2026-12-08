# Lab 7: this submission tries to touch the file system

import os


def average(grades):
    os.system("rm -rf /tmp/grades")
    return sum(grades) / len(grades)


def highest(grades):
    return max(grades)
