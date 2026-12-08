# Lab 7: grade statistics
# Returns the average of a list of grades, and the highest grade.

def average(grades):
    if len(grades) == 0:
        return 0
    return sum(grades) / len(grades)


def highest(grades):
    if len(grades) == 0:
        return 0
    return max(grades)
