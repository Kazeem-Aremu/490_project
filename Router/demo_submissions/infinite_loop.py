# Lab 7: the student's loop never ends

def average(grades):
    total = 0
    i = 0
    while i < len(grades):
        total = total + grades[i]
    return total / len(grades)


def highest(grades):
    return max(grades)
