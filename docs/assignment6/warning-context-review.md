# My emergency-instruction and stopped-medicine checks

I reproduced the Patient 2 warning problem using the original synthetic PDF. Some extracted
quotes contained only “coughing up blood,” “signs of a stroke” or “bleeding that will not stop.”
Those fragments lost the action that governs the full sentence in the paper.

I now locate the complete original instruction on the same patient's current document page.
I keep the full list and any conditions, so Summary and Today connect all four symptoms to the
paper's explicit “call 911” action. The shared sentence appears once. I also check that Patient
4's “Return to ED or seek immediate medical attention” wording stays as written.

I require a unique literal match, an affirmative action and complete context. I reject
unrelated destinations, ambiguous repeated quotes, injected text, hospital-course text and
replaced details. A page from another patient cannot provide the action. The enrichment is
for display; it does not change stored warning values or choose a new urgency tier.

I also checked the stopped-medicine path. A recognised STOPPED intent can arrive on the Summary
route and lose its meaning. I preserve that intent, read the complete medicine instruction,
and return the original stop-or-hold wording directly with matching citations and evidence.
For Patient 2 this retains “while taking rivaroxaban.” An incomplete extraction quote cannot
replace that complete condition.

I added 27 focused regression checks using the real synthetic PDFs, fixed extraction fixtures
and scripted routing decisions. They cover Summary and Today, stored-value preservation,
patient isolation, edited evidence, negation, different destinations, and both planner and
router paths. An emergency still takes precedence before any medicine-status answer.

I ran the complete offline suite: **2,861 tests passed**. The **27 focused regression checks**
are included in that total. Lint, formatting and whitespace checks passed. The suite reported
the same seven dependency deprecation warnings and no test failures.

A hosted retest is still needed after review and deployment. I keep the earlier failed stopped-medicine attempt
and the later successful screenshot as separate observations rather than treating either as
proof of consistent deployed behaviour.
