//! Окно ЭОМ-Конструктора и связь с модулем расчёта (Python, папка engine рядом с программой).
//! Модуль запускается один раз; обмен — по одной строке JSON через stdin и stdout, сеть не используется.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::{Mutex, PoisonError};

use tauri::Manager;

/// Больше такого ответа расчёт не даёт: защита от неограниченного чтения в память.
const MAX_ANSWER: u64 = 64 * 1024 * 1024;
/// Файлы, которые создаёт сама программа. Другие она не показывает.
const OWN_FILES: [&str; 5] = ["dxf", "pdf", "xlsx", "docx", "eom"];

struct Engine {
    child: Child,
    stdin: ChildStdin,
    stdout: BufReader<ChildStdout>,
}

impl Engine {
    fn start(path: &Path) -> Result<Self, String> {
        let mut command = Command::new(path);
        command
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            command.creation_flags(CREATE_NO_WINDOW);
        }
        let mut child = command
            .spawn()
            .map_err(|e| format!("Модуль расчёта не запустился: {e}"))?;
        let stdin = child.stdin.take().ok_or("Нет канала к модулю расчёта")?;
        let stdout = child.stdout.take().ok_or("Нет канала от модуля расчёта")?;
        Ok(Self {
            child,
            stdin,
            stdout: BufReader::new(stdout),
        })
    }

    fn ask(&mut self, request: &str) -> Result<String, String> {
        writeln!(self.stdin, "{request}")
            .and_then(|()| self.stdin.flush())
            .map_err(|e| format!("Модуль расчёта не принял запрос: {e}"))?;
        let mut answer = String::new();
        let read = self
            .stdout
            .by_ref()
            .take(MAX_ANSWER)
            .read_line(&mut answer)
            .map_err(|e| format!("Модуль расчёта не ответил: {e}"))?;
        if read == 0 || !answer.ends_with('\n') {
            return Err("Модуль расчёта остановился. Повторите действие.".into());
        }
        Ok(answer)
    }
}

impl Drop for Engine {
    fn drop(&mut self) {
        // Процесс мог уже завершиться сам, поэтому результат не важен.
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[derive(Default)]
struct EngineSlot(Mutex<Option<Engine>>);

impl EngineSlot {
    /// После сбоя модуль удаляется, и следующий запрос запустит новый.
    /// Сам запрос не повторяется: запись файлов нельзя молча выполнить дважды.
    fn ask(&self, request: &str) -> Result<String, String> {
        let mut slot = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        let mut engine = match slot.take() {
            Some(engine) => engine,
            None => Engine::start(&engine_path()?)?,
        };
        let answer = engine.ask(request)?;
        *slot = Some(engine);
        Ok(answer)
    }

    fn stop(&self) {
        self.0.lock().unwrap_or_else(PoisonError::into_inner).take();
    }
}

fn engine_path() -> Result<PathBuf, String> {
    let program = std::env::current_exe().map_err(|e| format!("Не найден путь программы: {e}"))?;
    let folder = program.parent().ok_or("Не найдена папка программы")?;
    Ok(folder
        .join("engine")
        .join(format!("eom-engine{}", std::env::consts::EXE_SUFFIX)))
}

/// Запрос к модулю расчёта. Ожидание — в отдельном потоке, окно не подвисает.
#[tauri::command]
async fn engine(app: tauri::AppHandle, request: String) -> Result<String, String> {
    if request.contains(['\n', '\r']) {
        return Err("Запрос должен быть одной строкой".into());
    }
    tauri::async_runtime::spawn_blocking(move || app.state::<EngineSlot>().ask(&request))
        .await
        .map_err(|e| format!("Сбой потока: {e}"))?
}

/// Показать готовый файл в папке. Сам файл не запускается.
#[tauri::command]
fn reveal(path: String) -> Result<(), String> {
    let file = own_file(&path)?;
    tauri_plugin_opener::reveal_item_in_dir(file).map_err(|e| e.to_string())
}

fn own_file(path: &str) -> Result<&Path, String> {
    let file = Path::new(path);
    let kind = file
        .extension()
        .and_then(|x| x.to_str())
        .unwrap_or_default()
        .to_lowercase();
    if !file.is_absolute() || !OWN_FILES.contains(&kind.as_str()) {
        return Err("Программа показывает только свои файлы".into());
    }
    if !file.is_file() {
        return Err("Файла уже нет на этом месте".into());
    }
    Ok(file)
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .manage(EngineSlot::default())
        .invoke_handler(tauri::generate_handler![engine, reveal])
        .build(tauri::generate_context!())
        .expect("не удалось запустить ЭОМ-Конструктор");
    app.run(|app, event| {
        if let tauri::RunEvent::Exit = event {
            app.state::<EngineSlot>().stop();
        }
    });
}

#[cfg(test)]
mod tests {
    use super::own_file;

    #[test]
    fn foreign_files_are_refused() {
        for path in ["C:\\Windows\\System32\\cmd.exe", "/bin/sh", "report.docx", ""] {
            assert!(own_file(path).is_err(), "{path}");
        }
    }
}
