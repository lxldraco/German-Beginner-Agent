# Curated Exercise Generation Guide

## Scope

Build the shared German A1/A2 exercise bank during development. Review and validate each batch before release. The released bank must work offline as a ready-to-use source for regular practice and as a fallback for live generation.

## Select curriculum targets

Use CEFR_A1_A2_Exercise_Guide.md for difficulty and the three files under Curriculum/ for scope and sequence. Cover Vocabulary, Dialog, and Grammar across A1 and A2. Track coverage by level, module, and curriculum ID. Prioritize common everyday topics and follow prerequisite order. Use one primary objective per item. Give Vocabulary exactly one curr_tag and Dialog or Grammar one to three valid curriculum IDs.

## Write and review items

Write all learner-facing directions, scenarios, meaning cues, hints, and explanations in English. Use standard German for practice sentences, utterances, words being studied, and accepted answers. Keep any German examples in hints and explanations embedded in English prose. For Vocabulary, cue the intended word or form. For Dialog, give a short situation and make the required du or Sie register clear. For Grammar, use a focused blank or constrained response. Write a hint that helps the learner without giving away the answer, and explain the tested meaning or form in one or two sentences.
List 1–8 distinct acceptable answers, with the most natural first. Keep each answer within 180 characters and exclude reserved commands. Include valid wording variants the prompt allows. Leave spelling normalization and typo tolerance to the answer checker. Rewrite prompts whose valid answers are too numerous to list reliably.

## Validate and release

Use the shared exercise JSON schema with source set to curated. Let the application compute the stable ID from the mode and normalized prompt. Check the schema, curriculum IDs, level, duplicate prompts, and accepted answers. Spot-check each batch for natural phrasing and consistent difficulty. The practice planner assigns New or Review based on each learner’s history.
