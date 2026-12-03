def quote(vip, prices):
    discount = 0
    if vip:
        discount = 10
    else:
        discount = 2
    total = 0
    for price in prices:
        total += price
    preview = total
    return total - discount
