# Gradients

`blend(start, end, t)` mixes two colours channel by channel. A value of `t`
near 0 stays close to the first colour, and a value near 1 stays close to the
second. The centre of a black to white gradient is a mid grey.

The behaviour is deliberately simple: the mix is done on the stored channel
values, so we favour speed over a perceptually even ramp.
