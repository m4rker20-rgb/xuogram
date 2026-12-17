/// Событие, которое хост отправляет плагину.
/// Минимальная версия — плоский JSON.
#[derive(Debug, Clone)]
pub struct Event {
    pub hook: String,
    pub json: String,
}

impl Event {
    pub fn outgoing_message(chat_id: i64, message_id: i64, sender_id: i64, text: &str) -> Self {
        Self::outgoing_message_scheduled(chat_id, message_id, sender_id, text, false)
    }

    /// Исходящее сообщение с флагом «по расписанию» (options.scheduled).
    pub fn outgoing_message_scheduled(
        chat_id: i64,
        message_id: i64,
        sender_id: i64,
        text: &str,
        scheduled: bool,
    ) -> Self {
        Self {
            hook: "on_outgoing_message".into(),
            json: format!(
                r#"{{"hook":"on_outgoing_message","chat_id":{chat_id},"message_id":{message_id},"sender_id":{sender_id},"out":true,"scheduled":{scheduled},"text":{}}}"#,
                json_escape(text)
            ),
        }
    }

    /// Правка существующего сообщения (своего): отправляется ПЕРЕД запросом
    /// к серверу; плагин может переписать новый текст (xuo.rewrite).
    pub fn message_edit(chat_id: i64, message_id: i64, text: &str) -> Self {
        Self {
            hook: "on_message_edit".into(),
            json: format!(
                r#"{{"hook":"on_message_edit","chat_id":{chat_id},"message_id":{message_id},"out":true,"text":{}}}"#,
                json_escape(text)
            ),
        }
    }

    pub fn incoming_message(chat_id: i64, message_id: i64, sender_id: i64, text: &str) -> Self {
        Self {
            hook: "on_incoming_message".into(),
            json: format!(
                r#"{{"hook":"on_incoming_message","chat_id":{chat_id},"message_id":{message_id},"sender_id":{sender_id},"out":false,"text":{}}}"#,
                json_escape(text)
            ),
        }
    }

    pub fn command(name: &str, args: &str, chat_id: i64) -> Self {
        Self {
            hook: "command".into(),
            json: format!(
                r#"{{"hook":"command","name":{},"args":{},"chat_id":{chat_id}}}"#,
                json_escape(name),
                json_escape(args)
            ),
        }
    }
}

pub fn json_escape(s: &str) -> String {
    serde_json::to_string(s).unwrap_or_else(|_| "\"\"".into())
}