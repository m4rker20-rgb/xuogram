/// Значение JSON как f64 (число или строка-число).
pub fn value_as_f64(v: &serde_json::Value) -> Option<f64> {
    v.as_f64().or_else(|| {
        v.as_str().and_then(|s| s.trim().parse::<f64>().ok())
    })
}

/// Поиск узла в снимке дерева (payload "tree"): по objectName ("name"),
/// по классу ("class") или пути "name/class". Возвращает первый узел,
/// у которого поле name или class содержит needle (без учёта регистра).
pub fn ui_find_node(root: &serde_json::Value, needle: &str) -> Option<serde_json::Value> {
    let needle = needle.to_ascii_lowercase();
    let tokens: Vec<String> = needle
        .split('/')
        .map(|t| t.trim().to_ascii_lowercase())
        .filter(|t| !t.is_empty())
        .collect();
    if tokens.is_empty() {
        return None;
    }
    // Обход в глубину: ищем последовательность tokens по цепочке
    // (name и class узла должны содержать токены по порядку).
    let mut stack = vec![(root, 0usize)];
    while let Some((node, depth)) = stack.pop() {
        let name = node
            .get("name")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        let class = node
            .get("class")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        let matched = name.contains(&tokens[depth]) || class.contains(&tokens[depth]);
        let next_depth = if matched { depth + 1 } else { depth };
        if next_depth == tokens.len() {
            return Some(node.clone());
        }
        if let Some(children) = node.get("children").and_then(|v| v.as_array()) {
            for child in children {
                stack.push((child, next_depth));
            }
        }
    }
    None
}