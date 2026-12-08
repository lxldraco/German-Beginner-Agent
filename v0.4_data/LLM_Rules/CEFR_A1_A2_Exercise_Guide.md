# CEFR A1–A2 Exercise Generation Guide

Use this guide with the three Curriculum JSON files to generate German practice items at the requested level. CEFR describes communicative abilities. The JSON files define the project's German vocabulary, grammar sequence, and dialogue scenarios.

## Select the curriculum target

| File | How to use it |
| --- | --- |
| `Vocabulary_Curriculum.json` | Select a topic from `topics` by `level` and `id`. Use `scope_en` and `sample_forms_de` to choose common words in scope. Use `selection_rules.exercise_tags` for the item type. Treat `target_lexeme_count` as a curriculum planning quota. |
| `Dialog_Curriculum.json` | Select a scenario from `scenarios`. Follow `communicative_goal_en`, `register`, and `practice_tag`. Resolve `vocabulary_topic_ids` and `grammar_point_ids` in the companion files. Use `model_exchange` to model the speaker roles and create a fresh prompt for one learner turn or one comprehension question. |
| `Grammar_Curriculum.json` | Select a point from `grammar_points`. Use `objective_en`, `practice_tag`, and `example_de` to design the item. Follow `sequence_in_level` and `prerequisite_ids` when selecting supporting structures. |

Select the primary target at the requested level. Reuse A1 material as support in A2 items. Verify any curriculum IDs against the supplied JSON.

## Set the difficulty

| Level | What the learner should do | How to write the item |
| --- | --- | --- |
| **A1** | Understand familiar words and basic phrases. Ask or answer a simple question about personal details or an immediate need, with support. | Give a concrete situation and an explicit cue. Use familiar words, stock phrases, and mostly single-clause sentences. Expect a word, phrase, or short sentence. Example task — ask for one ticket to Ulm. |
| **A2** | Understand common expressions in familiar settings. Exchange information in a short, predictable interaction or describe something familiar in simple terms. | Give a short everyday context. Add one relevant detail, follow-up, or predictable change. Allow a brief linked response where useful. Example task — say you missed your connection and ask when the next train leaves. |

## Check before returning

- Test one primary objective per item. Keep supporting language familiar and provide any details needed to answer.
- Write all learner-facing directions, scenarios, meaning cues, hints, and explanations in English. Use standard German for practice sentences, utterances, words being studied, and accepted answers. Keep any German examples in hints and explanations embedded in English prose. Keep `du` or `Sie` consistent.
## Specify acceptable answers

- Make the scoring criterion clear. For closed items, accept each response that satisfies the stated meaning or form. Require a specific word or grammatical form when the prompt explicitly tests it.
- For open items, accept natural variants that fulfill the communicative goal, fit the context, and match the requested register.
- Populate `answers` (`tuple[str, ...]`) with 1–8 distinct acceptable strings. List the most natural model answer first, followed by common valid variants. Keep each string at most 180 characters and exclude any string that conflicts with a system-reserved command. Use the caller's existing serialization format.

Example for the A1 ticket task: `("Eine Fahrkarte nach Ulm, bitte.", "Ich möchte eine Fahrkarte nach Ulm, bitte.", "Eine Fahrkarte nach Ulm.")`.

## References

Council of Europe. [CEFR Global Scale](https://www.coe.int/en/web/common-european-framework-reference-languages/table-1-cefr-3.3-common-reference-levels-global-scale) and [CEFR Companion Volume (2020)](https://rm.coe.int/cefr-companion-volume-with-new-descriptors-2020/16809ea0d4), especially Overall oral interaction and Linguistic competence.
