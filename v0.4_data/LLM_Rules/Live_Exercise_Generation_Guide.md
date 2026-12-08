# Live Exercise Generation Guide

## Inputs

Generate exercises at runtime for the learner’s next practice plan. Use the requested level, module, and number of slots supplied by Agent Core. Base difficulty on CEFR_A1_A2_Exercise_Guide.md and select valid targets from Curriculum/. Prioritize uncovered curriculum targets for new exercises within the requested level and module. Agent Core supplies coverage from formal submissions and determines the review candidates using the learner’s weaknesses. When all eligible targets are covered, use curriculum order for the remaining new slots.

## Generate

Keep the planner’s New and Review allocation. Reuse the original item and stable ID when the plan calls for exact review. For new items, use a fresh everyday context, one primary objective, and familiar supporting language. For example, an A1 learner who struggles with articles can practice the same form with a different familiar noun.
Write a concise prompt, a helpful hint, and a short explanation. Write all learner-facing directions, scenarios, meaning cues, hints, and explanations in English. Use standard German for practice sentences, utterances, words being studied, and accepted answers. Keep any German examples in hints and explanations embedded in English prose. Make the needed form or register explicit. Provide 1–8 distinct acceptable answers, most natural first, each within 180 characters and free of reserved commands. Constrain the prompt if the acceptable answers cannot be listed reliably. Leave normalization and typo tolerance to the answer checker.

## Validate and fall back

Return only exercise JSON in the caller’s expected format. Use the shared schema with source set to live for newly generated items. Vocabulary uses one valid curr_tag, and Dialog and Grammar use one to three. Agent Core computes stable IDs using Exercise_ID_Rules.json and checks the requested level, module, count, curriculum IDs, answer limits, and duplicates.
Keep validated items. If the call fails or leaves unfilled slots, use eligible curated items at the requested level and module. Preserve each reused item’s original source. When the bank cannot fill the requested slots, return the available items and report the shortfall to the planner.
