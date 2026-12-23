//! Checks English text with Harper. Reads one JSON request per line from stdin,
//! writes one JSON answer per line to stdout. Uses no network and no files.
//!
//! {"id": 1, "text": "...", "dialect": "British"}
//! {"id": 1, "english": true, "issues": [{"rule", "kind", "start", "end", "message", "fixes"}]}
//!
//! Offsets count Unicode characters. A fix is ["replace" | "after" | "remove", text].
use std::io::{self, BufRead, Write};

use harper_core::language_detection::is_doc_likely_english;
use harper_core::linting::{LintGroup, Suggestion};
use harper_core::parsers::PlainEnglish;
use harper_core::spell::FstDictionary;
use harper_core::{Dialect, Document};
use serde_json::{json, Value};

fn dialect(name: &str) -> Dialect {
    match name {
        "British" => Dialect::British,
        "Canadian" => Dialect::Canadian,
        "Australian" => Dialect::Australian,
        _ => Dialect::American,
    }
}

fn fix(suggestion: &Suggestion) -> Value {
    match suggestion {
        Suggestion::ReplaceWith(text) => json!(["replace", String::from_iter(text)]),
        Suggestion::InsertAfter(text) => json!(["after", String::from_iter(text)]),
        Suggestion::Remove => json!(["remove", ""]),
    }
}

fn main() {
    let dictionary = FstDictionary::curated();
    let mut current = "American".to_string();
    let mut linter = LintGroup::new_curated(dictionary.clone(), dialect(&current));
    let mut out = io::stdout().lock();

    for line in io::stdin().lock().lines() {
        let Ok(line) = line else { break };
        let Ok(request) = serde_json::from_str::<Value>(&line) else { continue };
        let text = request["text"].as_str().unwrap_or("");
        let wanted = request["dialect"].as_str().unwrap_or("American");
        if wanted != current {
            current = wanted.to_string();
            linter = LintGroup::new_curated(dictionary.clone(), dialect(&current));
        }
        let document = Document::new_curated(text, &PlainEnglish);
        let issues: Vec<Value> = linter
            .organized_lints(&document)
            .iter()
            .flat_map(|(rule, lints)| {
                lints.iter().map(move |lint| {
                    json!({
                        "rule": rule,
                        "kind": lint.lint_kind.to_string_key(),
                        "start": lint.span.start,
                        "end": lint.span.end,
                        "message": lint.message,
                        "fixes": lint.suggestions.iter().map(fix).collect::<Vec<_>>(),
                    })
                })
            })
            .collect();
        let answer = json!({
            "id": request["id"],
            "english": is_doc_likely_english(&document, &dictionary),
            "issues": issues,
        });
        if writeln!(out, "{answer}").and_then(|_| out.flush()).is_err() {
            break;
        }
    }
}
