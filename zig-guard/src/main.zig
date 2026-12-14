const std = @import("std");

// zig-guard — страж песочницы xuoGram.
//
// USAGE:
//   zig-guard allow <root> <path>          — exit 0 если canonical(path) внутри
//                                            canonical(root); exit 1 = DENY,
//                                            exit 2 = неверное использование
//   zig-guard protect <plugins> <plugin> <path>
//                                          — exit 0 если запись path допустима:
//                                            path внутри plugins/<plugin>/ И не
//                                            трогает чужие settings.toml,
//                                            router.rout и manifest.toml чужих
//                                            плагинов; иначе exit 1
//
// Канонизация: realpath (разрешает симлинки, .., точки монтирования),
// сравнение префикса с учётом границы пути (root/plugins не пропустит root/plugins2).

// Служебные файлы в корне plugins/, которые плагину трогать нельзя.
const PROTECTED_ROOT_FILES = [_][]const u8{
    "router.rout",
    "xuogram.log",
    "settings.moi",
};

fn usage() void {
    std.debug.print(
        "usage: zig-guard allow <root> <path>\n" ++
            "       zig-guard protect <plugins_dir> <plugin_id> <path>\n",
        .{},
    );
}

pub fn main(init: std.process.Init) !void {
    var gpa = std.heap.DebugAllocator(.{}){};
    const alloc = gpa.allocator();

    // Zig 0.17: std.process.argsAlloc удалён; toSlice требует arena-аллокатор.
    var args_arena = std.heap.ArenaAllocator.init(alloc);
    defer args_arena.deinit();
    const args = try init.minimal.args.toSlice(args_arena.allocator());

    if (args.len < 4) {
        usage();
        std.process.exit(2);
    }
    const mode = args[1];

    if (std.mem.eql(u8, mode, "allow")) {
        if (args.len != 4) {
            usage();
            std.process.exit(2);
        }
        const verdict = guard(alloc, init.io, args[2], args[3]) catch |e| {
            std.debug.print("DENY: guard error: {s}\n", .{@errorName(e)});
            std.process.exit(1);
        };
        switch (verdict) {
            .allow => {
                std.debug.print("ALLOW {s}\n", .{args[3]});
                std.process.exit(0);
            },
            .deny => |reason| {
                std.debug.print("DENY: {s}\n", .{reason});
                std.process.exit(1);
            },
        }
    } else if (std.mem.eql(u8, mode, "protect")) {
        if (args.len != 5) {
            usage();
            std.process.exit(2);
        }
        const verdict = protect(
            alloc,
            init.io,
            args[2],
            args[3],
            args[4],
        ) catch |e| {
            std.debug.print("DENY: protect error: {s}\n", .{@errorName(e)});
            std.process.exit(1);
        };
        switch (verdict) {
            .allow => {
                std.debug.print("ALLOW {s}\n", .{args[4]});
                std.process.exit(0);
            },
            .deny => |reason| {
                std.debug.print("DENY: {s}\n", .{reason});
                std.process.exit(1);
            },
        }
    } else {
        usage();
        std.process.exit(2);
    }
}

const Verdict = union(enum) {
    allow: void,
    deny: []const u8,
};

fn guard(alloc: std.mem.Allocator, io: std.Io, root: []const u8, path: []const u8) !Verdict {
    // root обязан существовать и быть каноничным
    const canon_root = std.Io.Dir.realPathFileAlloc(.cwd(), io, root, alloc) catch
        return Verdict{ .deny = "root не существует или недоступен" };
    defer alloc.free(canon_root);

    // путь обязан существовать: realpath разрешает симлинки и ..
    const canon_path = std.Io.Dir.realPathFileAlloc(.cwd(), io, path, alloc) catch
        return Verdict{ .deny = "path не существует или недоступен" };
    defer alloc.free(canon_path);

    if (canon_path.len < canon_root.len)
        return Verdict{ .deny = "path короче root" };

    if (!startsWithIgnoreCase(canon_path, canon_root))
        return Verdict{ .deny = "path вне root после канонизации" };

    // граница: следующий символ обязан быть разделителем или концом строки
    if (canon_path.len > canon_root.len) {
        const c = canon_path[canon_root.len];
        if (c != '/' and c != '\\')
            return Verdict{ .deny = "граница пути не совпала (root/plugins vs root/plugins2)" };
    }
    return Verdict{ .allow = {} };
}

fn startsWithIgnoreCase(haystack: []const u8, needle: []const u8) bool {
    if (haystack.len < needle.len) return false;
    return std.ascii.eqlIgnoreCase(haystack[0..needle.len], needle);
}

/// Режим protect: запись path допустима ТОЛЬКО если:
///   1) каноничный path внутри каноничного plugins/<plugin_id>/ (своя песочница);
///   2) path не路由 router.rout / xuogram.log / чужие manifest.toml.
/// path может не существовать (создание файла) — канонизируем ближайшего
/// существующего родителя и проверяем его.
fn protect(
    alloc: std.mem.Allocator,
    io: std.Io,
    plugins_dir: []const u8,
    plugin_id: []const u8,
    path: []const u8,
) !Verdict {
    // id плагина — безопасное имя папки: одна секция, без разделителей.
    if (plugin_id.len == 0 or plugin_id.len > 64)
        return Verdict{ .deny = "plugin_id пустой или слишком длинный" };
    for (plugin_id) |c| {
        const ok = (c >= 'a' and c <= 'z') or (c >= '0' and c <= '9') or
            c == '-' or c == '_';
        if (!ok) return Verdict{ .deny = "plugin_id содержит недопустимый символ" };
    }

    const canon_plugins = std.Io.Dir.realPathFileAlloc(.cwd(), io, plugins_dir, alloc) catch
        return Verdict{ .deny = "plugins_dir не существует" };
    defer alloc.free(canon_plugins);

    // Канонизируем сам путь (если существует) или ближайшего родителя.
    var canon_path_buf: [std.fs.max_path_bytes]u8 = undefined;
    var canon_path: []const u8 = undefined;
    if (std.Io.Dir.realPathFileAlloc(.cwd(), io, path, alloc)) |p| {
        defer alloc.free(p);
        if (p.len >= canon_path_buf.len)
            return Verdict{ .deny = "path слишком длинный" };
        @memcpy(canon_path_buf[0..p.len], p);
        canon_path = canon_path_buf[0..p.len];
    } else |_| {
        // Файла ещё нет — realpath ближайшего существующего предка.
        var dir_part = path;
        if (std.fs.path.dirname(path)) |d| {
            dir_part = d;
        } else {
            dir_part = ".";
        }
        const canon_parent = std.Io.Dir.realPathFileAlloc(.cwd(), io, dir_part, alloc) catch
            return Verdict{ .deny = "ни path, ни его родитель не существуют" };
        defer alloc.free(canon_parent);
        if (canon_parent.len >= canon_path_buf.len)
            return Verdict{ .deny = "path слишком длинный" };
        @memcpy(canon_path_buf[0..canon_parent.len], canon_parent);
        canon_path = canon_path_buf[0..canon_parent.len];
    }

    // Ожидаемая песочница: plugins/<plugin_id>.
    var sandbox_buf: [std.fs.max_path_bytes]u8 = undefined;
    if (canon_plugins.len + 1 + plugin_id.len >= sandbox_buf.len)
        return Verdict{ .deny = "слишком длинный путь песочницы" };
    @memcpy(sandbox_buf[0..canon_plugins.len], canon_plugins);
    sandbox_buf[canon_plugins.len] = std.fs.path.sep;
    @memcpy(
        sandbox_buf[canon_plugins.len + 1 ..][0..plugin_id.len],
        plugin_id,
    );
    const sandbox = sandbox_buf[0 .. canon_plugins.len + 1 + plugin_id.len];

    // 1) путь обязан быть внутри своей песочницы (граница пути).
    if (canon_path.len < sandbox.len)
        return Verdict{ .deny = "path вне песочницы плагина" };
    if (!startsWithIgnoreCase(canon_path, sandbox))
        return Verdict{ .deny = "path вне песочницы плагина (после канонизации)" };
    if (canon_path.len > sandbox.len) {
        const c = canon_path[sandbox.len];
        if (c != '/' and c != '\\')
            return Verdict{ .deny = "граница песочницы не совпала" };
    }

    // 2) служебные файлы корня plugins/ (на случай «../router.rout», который
    // канонизацией уже отсечён, — это страховка для абсолютных имён).
    const rel = canon_path[sandbox.len..];
    var rel_trim = rel;
    if (rel_trim.len > 0 and (rel_trim[0] == '/' or rel_trim[0] == '\\'))
        rel_trim = rel_trim[1..];
    for (PROTECTED_ROOT_FILES) |name| {
        if (std.ascii.eqlIgnoreCase(rel_trim, name))
            return Verdict{ .deny = "защищённый служебный файл plugins/" };
    }
    // manifest.toml чужих плагинов отсечён проверкой песочницы; свой
    // manifest плагин менять не должен тоже (его пишет только установка).
    if (std.ascii.eqlIgnoreCase(rel_trim, "manifest.toml"))
        return Verdict{ .deny = "manifest.toml иммунитетен (меняется только установкой)" };

    return Verdict{ .allow = {} };
}
