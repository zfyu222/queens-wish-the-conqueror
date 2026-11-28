#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <array>
#include <cstring>
#include <cwchar>
#include <memory>
#include <string_view>
#include <utility>
#include "MinHook.h"
#include "localization_core.hpp"
#include "build_signature.hpp"

#pragma comment(lib, "bcrypt.lib")
#pragma comment(lib, "gdi32.lib")
#pragma comment(lib, "user32.lib")

#ifdef QUEEN_WISH_ENHANCEMENT
extern "C" {
void enhancement_movement_entry();
void* enhancement_original_movement = nullptr;
}
#endif

namespace {
using Layout = void (*)(uint64_t, uint64_t, const char*, uint64_t, short, short, short, short);
using Expand = void (*)(char*);
using Blit = void (*)(void*, uint64_t, uint64_t, uint64_t, short, short, short);
using CreateTexture = void* (*)(void*, uint32_t, int, int, int);
using UpdateTexture = int (*)(void*, const void*, const void*, int);
using SetBlend = int (*)(void*, int);
using DestroyTexture = void (*)(void*);
using TooltipRows = void (*)(short, short, float, short*, short*);

struct Rect {
    short top, left, bottom, right;
};
static_assert(sizeof(Rect) == sizeof(uint64_t) && sizeof(void*) == 8);

Layout original_layout = nullptr;
TooltipRows original_tooltip_rows = nullptr;
CreateTexture create_texture = nullptr;
UpdateTexture update_texture = nullptr;
SetBlend set_blend = nullptr;
DestroyTexture destroy_texture = nullptr;
uintptr_t module_base = 0;
std::wstring root;
std::unordered_map<uint32_t, std::string> native_text;
std::unordered_map<std::string, std::string> resource_text;
avzh::Dictionary composed_text;
std::unordered_map<std::string, std::string> shortcut_actions;
std::unordered_map<std::string, std::string> stat_labels;
INIT_ONCE adapted = INIT_ONCE_STATIC_INIT;
bool adapter_ready = false;

template<typename Type> Type& engine(uintptr_t rva) {
    return *reinterpret_cast<Type*>(module_base + rva);
}

template<typename Type> Type imported(HMODULE module, const char* name) {
    auto address = GetProcAddress(module, name);
    if (!address) throw std::runtime_error(std::string("Missing SDL export ") + name);
    return reinterpret_cast<Type>(address);
}

uint64_t packed(Rect rect) {
    uint64_t result;
    std::memcpy(&result, &rect, sizeof result);
    return result;
}

Rect rectangle(uint64_t value) {
    Rect result;
    std::memcpy(&result, &value, sizeof result);
    return result;
}

std::wstring wide(const std::string& bytes) {
    if (bytes.empty()) return {};
    UINT codepage = CP_UTF8;
    DWORD flags = MB_ERR_INVALID_CHARS;
    int size = MultiByteToWideChar(codepage, flags, bytes.data(), static_cast<int>(bytes.size()), nullptr, 0);
    if (!size) {
        codepage = 1252;
        flags = 0;
        size = MultiByteToWideChar(codepage, flags, bytes.data(), static_cast<int>(bytes.size()), nullptr, 0);
    }
    if (!size) throw std::runtime_error("Could not decode display text");
    std::wstring result(size, L'\0');
    MultiByteToWideChar(codepage, flags, bytes.data(), static_cast<int>(bytes.size()), result.data(), size);
    return result;
}

void read_registry(const std::wstring& path) {
    std::ifstream input(path.c_str(), std::ios::binary);
    auto read = [&](void* data, size_t size) {
        if (!input.read(static_cast<char*>(data), size)) throw std::runtime_error("Cannot read translation registry");
    };
    auto word = [&]() {
        uint32_t value;
        read(&value, sizeof value);
        return value;
    };
    auto string = [&read](size_t size) {
        if (size == 0 || size > 16384) throw std::runtime_error("Unsupported registry record size");
        std::string result(size, '\0');
        read(result.data(), size);
        return result;
    };
    char header[8];
    read(header, sizeof header);
    if (std::memcmp(header, "QWLOC01", 8) != 0) throw std::runtime_error("Unexpected registry version");
    const auto count = word();
    if (count == 0 || count >= 46656) throw std::runtime_error("Unsupported record count");
    std::unordered_map<std::string, std::string> consensus;
    for (uint32_t index = 0; index < count; ++index) {
        const auto rva = word();
        const auto source_size = word();
        const auto target_size = word();
        auto source = string(source_size);
        auto target = string(target_size);
        if (rva == 0) {
            if (source.size() != 5 || !resource_text.emplace(source, target).second)
                throw std::runtime_error("Invalid or repeated resource marker");
            continue;
        }
        if (rva >= verified_image_size || source.size() >= verified_image_size - rva ||
            std::memcmp(reinterpret_cast<const void*>(module_base + rva), source.c_str(), source.size() + 1) ||
            !native_text.emplace(rva, target).second)
            throw std::runtime_error("Native source no longer matches verified build");
        if (rva >= 0xfbb30 && rva <= 0xfbdae)
            shortcut_actions.emplace(source, target);
        // The skill screen copies these labels into a stack buffer and appends ':'.
        if ((rva >= 0xe1a28 && rva <= 0xe1af0) || (rva >= 0xe1e98 && rva <= 0xe1ed0))
            stat_labels.emplace(source, target);
        const auto [found, inserted] = consensus.emplace(source, target);
        if (!inserted && found->second != target) found->second.clear();
    }
    if (input.peek() != std::char_traits<char>::eof()) throw std::runtime_error("Unexpected registry tail");
    for (const auto& [source, target] : consensus) {
        if (!target.empty()) composed_text.add(source, target);
    }
    composed_text.prepare();
}

bool localize_ui(const std::string& source, std::string& target) {
    // Inline labels and confirmation are assembled as short values by the UI.
    static const std::unordered_map<std::string, std::string> labels{
        {"Body", "体型"}, {"Sex", "性别"}, {"Face", "面容"}, {"1. OK.", "1. 确定。"},
        {" |+10% Bonus |to Speed.", " |速度 +10%"},
        {" |+5% to |Evasion.", " |闪避率 +5%"},
    };
    const auto label = labels.find(source);
    if (label != labels.end()) {
        target = label->second;
        return true;
    }

    static const std::regex shortcut(
        R"(^(.+) - +\(((?:(?:Shift|Ctrl|Control|Alt)[+\-])*(?:[A-Za-z0-9]|F(?:[1-9]|1[0-2])|Space|Tab|Enter|Return|Esc|Escape|Backspace|Delete|Home|End|PageUp|PageDown|Up|Down|Left|Right))\)$)");
    static const std::regex stat(
        R"(^([^:]+):(?: *([+\-]?[0-9]+%?))? *$)");
    static const std::regex cost(R"(^Costs ([0-9]+) energy\.$)");
    std::smatch match;
    if (std::regex_match(source, match, shortcut)) {
        const auto action = shortcut_actions.find(match[1].str());
        if (action != shortcut_actions.end()) {
            target = action->second;
        } else if (match[1] == "Wait") {
            target = "等待";
        } else {
            return false;
        }
        target += " - (" + match[2].str() + ")";
        return true;
    }
    if (std::regex_match(source, match, stat)) {
        const auto label = stat_labels.find(match[1].str());
        if (label != stat_labels.end()) {
            target = label->second + "：" + match[2].str();
            return true;
        }
    }
    if (std::regex_match(source, match, cost)) {
        target = "消耗 " + match[1].str() + " 点能量。";
        return true;
    }
    if (source.compare(0, 8, "Inspect ") == 0 && source.size() > 8) {
        std::string title;
        if (!composed_text.lookup("Inspect %s", title)) return false;
        const auto field = title.find("%s");
        if (field == std::string::npos) return false;
        title.replace(field, 2, source.substr(8));
        target = std::move(title);
        return true;
    }
    return false;
}

bool localize(const char* input, std::string& target) {
    if (!input || !*input) return false;
    const auto length = strnlen_s(input, 512);
    if (length == 512) return false;
    std::string_view source(input, length);
    bool found = false;
    const auto rva = reinterpret_cast<uintptr_t>(input) - module_base;
    if (rva < verified_image_size) {
        const auto native = native_text.find(static_cast<uint32_t>(rva));
        if (native != native_text.end() && avzh::format_parts(std::string(source)).size() == 1) {
            source = native->second;
            found = true;
        }
    }

    std::string composed;
    if (!found && (localize_ui(std::string(source), composed) ||
                   composed_text.lookup(std::string(source), composed))) {
        source = composed;
        found = true;
    }
    size_t offset = 0;
    while (offset < source.size()) {
        if (source[offset] == '~' && offset + 5 <= source.size()) {
            const auto marker = resource_text.find(std::string(source.substr(offset, 5)));
            if (marker != resource_text.end()) {
                target += marker->second;
                offset += 5;
                found = true;
                continue;
            }
        }
        target += source[offset++];
    }
    if (found && target.find('[') != std::string::npos) {
        static const std::regex variable(R"(\[(?:N|P|B|F[0-6])\])");
        std::string expanded;
        size_t end = 0;
        for (std::sregex_iterator it(target.begin(), target.end(), variable), last; it != last; ++it) {
            expanded.append(target, end, it->position() - end);
            char value[1024]{};
            std::memcpy(value, it->str().data(), it->length());
            reinterpret_cast<Expand>(module_base + 0xa7320)(value);
            expanded += value;
            end = it->position() + it->length();
        }
        expanded.append(target, end, std::string::npos);
        target.swap(expanded);
    }
    return found;
}

struct TextDib {
    HDC dc = CreateCompatibleDC(nullptr);
    HFONT font = nullptr;
    HBITMAP bitmap = nullptr;
    void* pixels = nullptr;
    explicit TextDib(int size) {
        if (!dc) return;
        // A positive height requests a complete GDI cell, including descent.
        font = CreateFontW(size, 0, 0, 0, FW_MEDIUM, FALSE, FALSE, FALSE,
                           DEFAULT_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS,
                           ANTIALIASED_QUALITY, DEFAULT_PITCH, L"Microsoft YaHei");
        if (font) SelectObject(dc, font);
    }
    ~TextDib() {
        if (dc) DeleteDC(dc);
        if (bitmap) DeleteObject(bitmap);
        if (font) DeleteObject(font);
    }
    bool prepare(int width, int height) {
        BITMAPINFO info{};
        info.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
        info.bmiHeader.biWidth = width;
        info.bmiHeader.biHeight = -height;
        info.bmiHeader.biPlanes = 1;
        info.bmiHeader.biBitCount = 32;
        bitmap = CreateDIBSection(dc, &info, DIB_RGB_COLORS, &pixels, nullptr, 0);
        if (!bitmap || !SelectObject(dc, bitmap)) return false;
        std::memset(pixels, 0, static_cast<size_t>(width) * height * 4);
        SetTextColor(dc, RGB(255, 255, 255));
        SetBkMode(dc, TRANSPARENT);
        return true;
    }
    int measure(const std::wstring& text) const {
        SIZE size{};
        if (!text.empty()) GetTextExtentPoint32W(dc, text.data(), static_cast<int>(text.size()), &size);
        return size.cx;
    }
};

int rasterize(TextDib& dib, const std::vector<std::wstring>& lines, int width, int line_step, bool centered) {
    TEXTMETRICW metrics{};
    if (lines.empty() || !GetTextMetricsW(dib.dc, &metrics)) return 0;
    const int leading = std::max(0, (line_step - static_cast<int>(metrics.tmHeight)) / 2);
    const size_t height = (lines.size() - 1) * line_step + leading + metrics.tmHeight;
    if (height == 0 || height > 4096 || !dib.prepare(width, static_cast<int>(height))) return 0;
    for (size_t index = 0; index < lines.size(); ++index) {
        const auto& line = lines[index];
        if (line.empty()) continue;
        const int x = centered ? std::max(0, (width - dib.measure(line)) / 2) : 0;
        if (!TextOutW(dib.dc, x, static_cast<int>(index) * line_step + leading,
                      line.data(), static_cast<int>(line.size()))) return 0;
    }
    GdiFlush();
    return static_cast<int>(height);
}

#ifdef QUEEN_WISH_ENHANCEMENT
#include "enhancement.hpp"
#endif

bool draw(const std::string& text, uint64_t bounds, short align, short font,
          short red, short green, short blue) {
    auto* renderer = engine<void*>(0x138178);
    if (!renderer || align < 0 || align > 2) return false;
    Rect rect = rectangle(bounds);
    rect.top += engine<short>(0x185834);
    rect.bottom += engine<short>(0x185834);
    rect.left += engine<short>(0x185830);
    rect.right += engine<short>(0x185830);
    using Clip = void (*)(Rect*, uint64_t);
    reinterpret_cast<Clip>(module_base + 0xace20)(&rect, engine<uint64_t>(0x138168));
    int width = rect.right - rect.left - 4;
    if (width <= 0 || width > 4096) return false;
    int line_step = 13;
    switch (font) {
        case 14: line_step = 17; break;
        case 15: line_step = 18; break;
        case 16: case 18: line_step = 19; break;
        case 20: case 22: case 24: line_step = 28; break;
    }
    auto rendered = wide(text);
    const auto is_identifier_character = [](wchar_t character) {
        return (character >= L'a' && character <= L'z') || (character >= L'A' && character <= L'Z') ||
               (character >= L'0' && character <= L'9');
    };
    bool opening = true;
    for (size_t index = 0; index < rendered.size(); ++index) {
        if (rendered[index] != L'_') continue;
        if (index > 0 && index + 1 < rendered.size() &&
            is_identifier_character(rendered[index - 1]) && is_identifier_character(rendered[index + 1])) continue;
        rendered[index] = opening ? L'“' : L'”';
        opening = !opening;
    }
    if (rendered.empty()) return true;
    const int nominal_step = line_step;
    int font_height = line_step + std::max(3, line_step / 5);
#ifdef QUEEN_WISH_ENHANCEMENT
    const int default_height = font_height;
    if (enhancement.font > 100) {
        font_height = (font_height * enhancement.font + 50) / 100;
        if (align != 0 && !(align == 2 && rendered.find(L'|') != std::wstring::npos))
            font_height = std::min(font_height, std::max(default_height, rect.bottom - rect.top - 2));
    }
#endif
    auto dib = std::make_unique<TextDib>(font_height);
    if (!dib->font) return false;
    if (align != 0) {
        if (rendered.find(L'|') != std::wstring::npos && align == 2) align = 0;
        while (align != 0 && font_height > 9 && dib->measure(rendered) > width) {
            dib = std::make_unique<TextDib>(--font_height);
            if (!dib->font) return false;
        }
    }
    auto lines = align == 0 ? avzh::wrap(rendered, width, [&](const auto& line) { return dib->measure(line); })
                            : std::vector<std::wstring>{std::move(rendered)};
    if (lines.empty()) return true;
#ifdef QUEEN_WISH_ENHANCEMENT
    if (align == 0 && font_height > default_height) {
        const int box_height = rect.bottom - rect.top - 2;
        // Short native measurement rectangles allow the tooltip to grow.
        // Tall fixed panels use their available text region.
        if (box_height >= default_height * 2) {
            while (font_height > default_height &&
                   lines.size() * static_cast<size_t>(font_height) > static_cast<size_t>(box_height)) {
                const int fitted = box_height / static_cast<int>(lines.size());
                font_height = std::max(default_height, std::min(fitted, font_height - 1));
                dib = std::make_unique<TextDib>(font_height);
                if (!dib->font) return false;
                lines = avzh::wrap(rendered, width, [&](const auto& line) { return dib->measure(line); });
            }
        }
    }
#endif
    line_step = std::max(nominal_step, font_height);
    // The engine uses the bottom bound to center labels, while its blitter
    // clips to the viewport. Dialogue bounds can be shorter than the text.
    const int bitmap_height = rasterize(*dib, lines, width, line_step, align == 1);
    if (!bitmap_height) return false;
    const size_t count = static_cast<size_t>(width) * bitmap_height;
    auto* pixels = static_cast<uint32_t*>(dib->pixels);
    for (size_t index = 0; index < count; ++index) {
        const auto alpha = pixels[index] & 0xff;
        pixels[index] = (alpha << 24) | 0xffffff;
    }
    auto* raw = create_texture(renderer, 0x16362004, 0, width, bitmap_height);
    if (!raw) return false;
    std::unique_ptr<void, DestroyTexture> texture(raw, destroy_texture);
    if (set_blend(raw, 1) != 0 || update_texture(raw, nullptr, pixels, width * 4) != 0) return false;
    const auto x = static_cast<short>(rect.left + 2);
    const auto y = static_cast<short>(align == 1 ? (rect.top + rect.bottom - bitmap_height) / 2 + 2 : rect.top + 2);
    Rect dest{y, x, static_cast<short>(y + bitmap_height), static_cast<short>(x + width)};
    Rect src{0, 0, static_cast<short>(bitmap_height), static_cast<short>(width)};
    auto& r = engine<float>(0xf9a5c);
    auto& g = engine<float>(0xf9a54);
    auto& b = engine<float>(0xf9a58);
    const auto previous = std::array{r, g, b};
    r = std::clamp(red / 31.0f, 0.0f, 1.0f);
    g = std::clamp(green / 31.0f, 0.0f, 1.0f);
    b = std::clamp(blue / 31.0f, 0.0f, 1.0f);
    reinterpret_cast<Blit>(module_base + 0x9fe0)(raw, packed(src), 0, packed(dest), 0, 0, 0);
    r = previous[0];
    g = previous[1];
    b = previous[2];
    engine<short>(0x185844) = static_cast<short>(line_step * lines.size());
    return true;
}

void draw_localized(uint64_t unused, uint64_t bounds, const char* source, uint64_t align,
                    short font, short red, short green, short blue) {
    try {
        std::string target;
        if (localize(source, target) && draw(target, bounds, static_cast<short>(align), font, red, green, blue))
            return;
    } catch (const std::exception&) {
        // Leave the original path available when a font or renderer call fails.
    }
    original_layout(unused, bounds, source, align, font, red, green, blue);
}

void draw_tooltip_rows(short x, short y, float opacity, short* bottom, short* width) {
    // The engine first measures at zero opacity, passing the same output
    // pointers back on its second call to draw the tooltip rows.
    auto* renderer = engine<void*>(0x138178);
    if (renderer && opacity > 0 && bottom && width && *bottom > 0 && *width > 0 &&
        *bottom < 2048 && *width < 2048 && engine<short>(0x18ae62) >= 0) {
        const uint32_t shade = (static_cast<uint32_t>(opacity * 240) << 24) | 0x261b13;
        std::unique_ptr<void, DestroyTexture> texture(
            create_texture(renderer, 0x16362004, 0, 1, 1), destroy_texture);
        if (texture && set_blend(texture.get(), 1) == 0 &&
            update_texture(texture.get(), nullptr, &shade, 4) == 0) {
            const int left = x + engine<short>(0x185830);
            const int top = y + engine<short>(0x185834);
            const Rect panel{static_cast<short>(top - 6), static_cast<short>(left - 6),
                             static_cast<short>(top + *bottom + 7), static_cast<short>(left + *width + 6)};
            auto& r = engine<float>(0xf9a5c);
            auto& g = engine<float>(0xf9a54);
            auto& b = engine<float>(0xf9a58);
            auto& a = engine<float>(0xf9a50);
            const auto previous = std::array{r, g, b, a};
            r = g = b = a = 1.0f;
            reinterpret_cast<Blit>(module_base + 0x9fe0)(
                texture.get(), packed({0, 0, 1, 1}), 0, packed(panel), 0, 0, 0);
            r = previous[0];
            g = previous[1];
            b = previous[2];
            a = previous[3];
        }
    }
    original_tooltip_rows(x, y, opacity, bottom, width);
}

void verify_executable(const std::wstring& path) {
    std::ifstream input(path.c_str(), std::ios::binary);
    std::vector<unsigned char> bytes{std::istreambuf_iterator<char>(input), {}};
    std::array<unsigned char, 32> hash{};
    if (!input || bytes.size() != verified_file_size ||
        BCryptHash(BCRYPT_SHA256_ALG_HANDLE, nullptr, 0, bytes.data(), static_cast<ULONG>(bytes.size()),
                   hash.data(), static_cast<ULONG>(hash.size())) < 0 || hash != verified_hash)
        throw std::runtime_error("Unsupported game executable");
}

BOOL CALLBACK initialize(PINIT_ONCE, PVOID parameter, PVOID*) noexcept {
    try {
        wchar_t path[32768];
        const auto length = GetModuleFileNameW(nullptr, path, static_cast<DWORD>(std::size(path)));
        if (!length || length == std::size(path)) throw std::runtime_error("Game path unavailable");
        const std::wstring executable(path, length);
        root = executable.substr(0, executable.find_last_of(L"\\/"));
        verify_executable(executable);
        module_base = reinterpret_cast<uintptr_t>(GetModuleHandleW(nullptr));
        auto address = reinterpret_cast<void*>(module_base + 0xa69e0);
        if (std::memcmp(address, layout_prologue.data(), layout_prologue.size()))
            throw std::runtime_error("Game layout signature mismatch");
        const auto sdl = static_cast<HMODULE>(parameter);
        create_texture = imported<CreateTexture>(sdl, "SDL_CreateTexture");
        update_texture = imported<UpdateTexture>(sdl, "SDL_UpdateTexture");
        set_blend = imported<SetBlend>(sdl, "SDL_SetTextureBlendMode");
        destroy_texture = imported<DestroyTexture>(sdl, "SDL_DestroyTexture");
        read_registry(root + L"\\QueenWishChinese\\resources.bin");
#ifdef QUEEN_WISH_ENHANCEMENT
        load_enhancement();
#endif
        if (MH_Initialize() != MH_OK ||
            MH_CreateHook(address, reinterpret_cast<void*>(&draw_localized),
                          reinterpret_cast<void**>(&original_layout)) != MH_OK ||
            MH_CreateHook(reinterpret_cast<void*>(module_base + 0xab2a0),
                          reinterpret_cast<void*>(&draw_tooltip_rows),
                          reinterpret_cast<void**>(&original_tooltip_rows)) != MH_OK ||
#ifdef QUEEN_WISH_ENHANCEMENT
            !create_enhancement_hooks() ||
#endif
            MH_EnableHook(MH_ALL_HOOKS) != MH_OK)
            throw std::runtime_error("Could not enable the translation layout adapter");
        adapter_ready = true;
    } catch (const std::exception& error) {
        if (!root.empty()) {
            std::ofstream log((root + L"\\QueenWishChinese\\runtime.log").c_str(), std::ios::app);
            log << error.what() << '\n';
        }
    }
    return TRUE;
}
}

#ifdef QUEEN_WISH_ENHANCEMENT
extern "C" void enhancement_advance_exploration() noexcept {
    advance_exploration();
}
#endif

extern "C" int SDL_Init(uint32_t flags) {
    auto module = GetModuleHandleW(L"SDL2_original.dll");
    if (!module) module = LoadLibraryExW(L"SDL2_original.dll", nullptr, LOAD_LIBRARY_SEARCH_APPLICATION_DIR);
    if (!module) return -1;
    const auto real = reinterpret_cast<int (*)(uint32_t)>(GetProcAddress(module, "SDL_Init"));
    if (!real) return -1;
    InitOnceExecuteOnce(&adapted, initialize, module, nullptr);
    if (!adapter_ready) {
        MessageBoxW(nullptr, L"汉化组件无法载入。请查看 QueenWishChinese\\runtime.log。",
                    L"女王之愿：征服者", MB_ICONERROR);
        return -1;
    }
    return real(flags);
}
