def f(x, utility):
    return sum(u * xi for u, xi in zip(utility, x))

def is_feasible(x, weight, capacity):
    return sum(w * xi for w, xi in zip(weight, x)) <= capacity



def two_flip(x,utility, weight, capacity):
    n = len(utility)
    x = x.copy()

    while True:
        improvement = False
        for i in range(n):
            for j in range(i + 1, n):
                x_prime = x.copy()
                x_prime[i] = 1 - x_prime[i]  
                x_prime[j] = 1 - x_prime[j]  

                if is_feasible(x_prime, weight, capacity) and f(x_prime, utility) > f(x, utility):
                    x = x_prime
                    improvement = True
                    break  #
            if improvement:
                break

        if not improvement:
            break

    return x

utility = [4, 2, 1, 2, 10, 2, 2, 1, 3, 2, 5, 3, 2, 8, 5, 2, 6, 12, 14, 6]
weight  = [12, 2, 2, 1, 4, 1, 2, 1, 2, 1, 3, 2, 1, 5, 3, 2, 4, 6, 7, 3]
initial_x = [1 if i % 2 == 0 else 0 for i in range(len(utility))]

capacity = 62

best_x = two_flip(initial_x, weight, utility, capacity)

print("Initial solution:  ", initial_x)
print("Initial utility:   ", f(initial_x, utility))
print("Initial weight:    ", sum(w * xi for w, xi in zip(weight, initial_x)))
print("-" * 40)
print("Improved solution: ", best_x)
print("Improved utility:  ", f(best_x, utility))
print("Improved weight:   ", sum(w * xi for w, xi in zip(weight, best_x)), f"/ {capacity}")







