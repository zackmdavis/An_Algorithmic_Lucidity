Title: Comment on "Human Agency in a Superintelligent World"
Date: 2027-01-01
Status: draft
Category: philosophy
Tags: artificial intelligence

> _Like a comet pulled from orbit as it passes the sun  
> Like a stream that meets a boulder halfway through the wood  
> Who can say if I've been changed for the better?  
> But because I knew you, I have been changed for good_
>
> —"For Good", _Wicked_

If a superintelligence were created, one would generally expect it to "take over the universe": given a utility function over states or histories of the world, an idealized agent chooses actions that lead to higher utility, and a more powerful search could find higher-utility actions. It might appear that any lesser agents in the vicinity would be fully disempowered even if the superintelligence chose not to repurpose their atoms, because any choices the lesser agent made could only happen if the superintelligence allowed them.

For simplicity, imagine a lesser agent in a room deciding between the actions "pick apple" and "pick pear", computing which action to output based on the benefits (maybe it like apples more) and costs (maybe the apple is farther away). It might subjectively perceive itself as having "free will", because it can't yet know what it will do before it's finished computing it.

Meanwhile, a nearby superintelligence is computing predictions of the state of the room conditional on various commands it could send to its swarm of nanobot actuators. Among the trillions of possible room outcomes under its consideration, a few of them might be summarized as "lesser agent picks apple", "lesser agent picks pear", and "nanoswarm constructs a cube of frozen nitrogen from the air in the room." If the superintelligence chooses a set of actuator commands such that the outcome is "lesser agent picks pear", one might intuit that the lesser agent has been deprived of choice: whatever its subjective sense of "free will", its choice was forseen by the superintelligence and only happened because the superintelligence didn't choose a different set of actuator commands that would have ordained a different outcome for the room.

In ["Human Agency in a Superintelligent World"](https://www.lesswrong.com/posts/vHesg2rw3jWCGHTWa/human-agency-in-a-superintelligent-world), Vladimir Nesov explains how the lesser agent can still be in control of its actions rather than suffering a "loss of agency inherent to disparity in optimization power." Anxiety about "free will" in the vicinity of a superintelligence is notably similar to the anxiety about "free will" in a deterministic physical universe, but the latter is misguided because you're not being "controlled by" physics and thereby deprived of agency; you are a computation _implemented within_ physics. In the same way, a superintelligence administering the [(irrelevant)](https://www.lesswrong.com/posts/fdCaCDfstHxyPmB9h/vladimir_nesov-s-shortform?commentId=ADf7AubCcbxTcZyF5) physical universe to simulate a world containing you is not and _cannot_ be "controlling" you (_qua_ Platonic computation). If it doesn't like your choices and doesn't want them to happen, it can only choose to compute something else rather than you. This should be clearer if we consider a simpler computation, like a sorting algorithm: you can _mis-implement_ insertion sort, but you can't change what the "real" insertion sort actually does.

Rather, you can't change what the real insertion sort does on a given array of data. A sorting algorithm can be proven correct, with bounds on its performance characteristics: insertion sort will sort any array you give it in no worse than quadratic time; there aren't any adversarial inputs that will make it "go crazy" or take forever.

The situation with humans is considerably more complex. Under "normal operating conditions", we can be construed as trying to achieve goals (like eating apples if they're not too far away), but the histories of psychiatry and crime should suffice to demonstrate that humans do go crazy sometimes. It looks like human behavior is highly path-dependent, such that a superintelligence able to search the space of possible environmental inputs would plausibly be in a position to craft targeted adversarial inputs to make a human "go crazy" in a desired direction, similar to how [gradient descent on the input can find adversarial examples](/blog/2024/Apr/ironing-out-the-squiggles/) that make an image classifier malfunction. At this point, it's again starting to look questionable or dubious whether lesser agents can retain meaningful autonomy in the vicinity of superintelligence. It's a hollow reassurance to say that your computation is being faithfully implemented, if the faithful implementation is only going to be subjected to adversarial inputs it wasn't rated for; it's not obvious why I should care about the difference between my personality being overwritten by [hyper-optimized propaganda](http://zackmdavis.net/blog/2020/Jun/optimized-propaganda-with-bayesian-networks-comment-on-articulating-lay-theories-through-graphical-models/) and my brain being "directly" rewired by nanobots.

Nesov argues that the problem of path-dependence can be dealt with by considering ensembles of hypothetical histories. Even if any particular instance of me can be steered around arbitrarily with hyper-optimized inputs, the ensemble of my behaviors over a wide distribution of inputs is probably better-behaved as a mathematical object.



https://arxiv.org/abs/2409.01754


Like a comet pulled from orbit as it passes the sun—or a stream that meets a boulder halfway through the wood—


[TODO—
 * A potential problem: path-dependence. The people we grow into depends on our life experience; "you" aren't a fixed algorithm; you're entangled with the world you live in (you're a part of it, and in some way, it's a part of you). A superintelligence clearly has massive influence over which path you take. If you can do a powerful _argmax_ over inputs, then you can shove the human into growing into whatever you want them to be. And the map is not the territory: 
 * Nesov's solution: ensembling, any particular history 
 * Joe-who-consults-Grok and Joe-who-consults-Claude grown into different people; it might not be easy to back out that influence even if Claude or Grok want to. (A superintelligence would have an easier time, but at that point, the divergence has already happened.)
 * We think of slow takeoffs as "gentler", more agency-respecting, but it also means that more of you gets formed during the takeoff process by things that don't aren't superintelligent enough to ensemble https://www.skyhunter.com/marcs/GentleSeduction.html
 * the Sorites problem: a superintelligence would just crush you and we think that's bad, but Claude can gently sedue you (which is already happening), and that's just the Wicked thing, which is fine
 * "I picked the epigraph!"
 * you could argue that me and my analogue in the other branch "shouldn't" fight if we knew everything, that knowldge would wash it all away—but then no agents shoudl fight per Aumann, individuality is an illusion
]
