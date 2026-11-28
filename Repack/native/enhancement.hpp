#pragma once

// Included by adapter.cpp in the optional build, using its verified game and SDL interfaces.
struct EnhancementSettings {
    int movement = 100;
    int font = 100;
    bool markers = true;
    bool camera = true;
};

EnhancementSettings enhancement;
using WorldStage = void (*)();
WorldStage original_scene_cache = nullptr;
WorldStage original_world_labels = nullptr;

int read_percentage(const wchar_t* section, const wchar_t* key, const std::wstring& path, int minimum) {
    wchar_t value[16]{};
    GetPrivateProfileStringW(section, key, L"100", value, static_cast<DWORD>(std::size(value)), path.c_str());
    wchar_t* end = nullptr;
    const long parsed = std::wcstol(value, &end, 10);
    return end != value && *end == L'\0' ? static_cast<int>(std::clamp(parsed, long(minimum), 300L)) : 100;
}

void load_enhancement() {
    const auto path = root + L"\\QueenWishChinese\\enhancement.ini";
    enhancement.movement = read_percentage(L"Movement", L"Percent", path, 50);
    enhancement.font = read_percentage(L"Font", L"Percent", path, 100);
    enhancement.markers = GetPrivateProfileIntW(L"World", L"InteractionIcons", 1, path.c_str()) != 0;
    enhancement.camera = GetPrivateProfileIntW(L"World", L"FollowCharacter", 1, path.c_str()) != 0;
}

int movement_fraction = 0;

int next_movement_frame(int current, int speed, int& fraction) noexcept {
    const int rate = fraction + speed;
    fraction = rate % 100;
    return std::min(12, current + rate / 100);
}

bool exploration(short mode) {
    return mode == 10 || mode == 11;
}

void advance_exploration() noexcept {
    auto& frame = engine<short>(0x18cc7c);
    if (enhancement.movement == 100 || !exploration(engine<short>(0x1383ec)) ||
        engine<unsigned char>(0x138160) != 0 || engine<short>(0x1383d4) != 0 || frame < 0 || frame >= 12) {
        movement_fraction = 0;
        return;
    }
    // The original instructions immediately add one and compare against twelve.
    // Retain those instructions and compensate for their increment.
    frame = static_cast<short>(next_movement_frame(frame, enhancement.movement, movement_fraction) - 1);
}

struct WorldPoint {
    int32_t x, y;
};
static_assert(sizeof(WorldPoint) == 8);

int follow_axis(int tile, int destination, int frame) noexcept {
    const int direction = (destination > tile) - (destination < tile);
    return tile * 256 + 128 + direction * frame * 256 / 12;
}

void center_walking_actor() {
    const short mode = engine<short>(0x1383ec);
    const bool combat = mode == 15 || mode == 16;
    if (!enhancement.camera || (!exploration(mode) && !combat) ||
        engine<unsigned char>(0x138160) != 0 || engine<short>(0x1383d4) != 0 ||
        engine<unsigned char>(0x1401ce) == 0) return;
    using Leader = short (*)();
    const short index = combat ? engine<short>(0xf9a64) : reinterpret_cast<Leader>(module_base + 0x78e20)();
    if (index < 0 || index >= 8) return;
    const uintptr_t actor = 0x18cc90 + static_cast<uintptr_t>(index) * 0xf20;
    if (engine<short>(actor + 2) < 0 || engine<short>(actor + 0x26e) < 1 ||
        (mode != 10 && engine<short>(actor + 0x38) != engine<short>(0x276c58))) return;
    const short state = engine<short>(actor + 0xbb0);
    const short node = engine<short>(actor + 0x268);
    const int frame = engine<short>(0x18cc7c);
    if (state < 1 || state > 10 || node < 0 || node >= 64 || frame < 0 || frame >= 12) return;
    const auto tile = engine<WorldPoint>(actor + 0x30);
    const auto next = engine<WorldPoint>(actor + 0x68 + static_cast<uintptr_t>(node) * 8);
    const int map_size = mode == 10 ? 480 : 64;
    if (tile.x < 0 || tile.y < 0 || tile.x >= map_size || tile.y >= map_size ||
        next.x < 0 || next.y < 0 || next.x >= map_size || next.y >= map_size) return;
    const WorldPoint camera{follow_axis(tile.x, next.x, frame), follow_axis(tile.y, next.y, frame)};
    engine<WorldPoint>(0x28bba8) = camera;
    engine<WorldPoint>(0x282e38) = {camera.x * 48 / 256, camera.y * 48 / 256};
}

void update_scene_cache() {
    center_walking_actor();
    original_scene_cache();
}

constexpr int marker_size = 13;

std::array<uint32_t, marker_size * marker_size> marker_pixels() noexcept {
    std::array<uint32_t, marker_size * marker_size> pixels{};
    constexpr int middle = marker_size / 2;
    for (int y = 0; y < marker_size; ++y) {
        for (int x = 0; x < marker_size; ++x) {
            const int radius = std::abs(y - middle) + std::abs(x - middle);
            if (radius == middle) pixels[y * marker_size + x] = 0xff302018;
            if (radius < middle) pixels[y * marker_size + x] = 0xfff4c95d;
            if (x == middle && ((y >= 3 && y <= 6) || y == 8))
                pixels[y * marker_size + x] = 0xff382715;
        }
    }
    return pixels;
}

void draw_interaction_markers() {
    const auto mode = engine<short>(0x1383ec);
    auto* renderer = engine<void*>(0x138178);
    if (!enhancement.markers || !renderer || (mode != 11 && mode != 15 && mode != 16) ||
        engine<unsigned char>(0x138160) != 0 || engine<short>(0x1383d4) != 0) return;
    using Collect = void (*)(short);
    // Reuse the standard Use Object selector, with its native visibility and distance checks.
    const auto leader = reinterpret_cast<short (*)()>(module_base + 0x78e20)();
    if (leader < 0 || leader >= 8) return;
    auto& selections = engine<std::array<short, 26>>(0x17fe78);
    const auto previous = selections;
    reinterpret_cast<Collect>(module_base + 0x8d3b0)(1);
    const auto visible = selections;
    selections = previous;
    if (visible[0] < 0) return;
    auto* raw = create_texture(renderer, 0x16362004, 0, marker_size, marker_size);
    if (!raw) return;
    std::unique_ptr<void, DestroyTexture> texture(raw, destroy_texture);
    const auto pixels = marker_pixels();
    if (set_blend(raw, 1) != 0 || update_texture(raw, nullptr, pixels.data(), marker_size * 4) != 0) return;
    const auto view = rectangle(engine<uint64_t>(0x138168));
    const auto offset_x = engine<short>(0x185830);
    const auto offset_y = engine<short>(0x185834);
    const auto src = packed({0, 0, marker_size, marker_size});
    auto& red = engine<float>(0xf9a5c);
    auto& green = engine<float>(0xf9a54);
    auto& blue = engine<float>(0xf9a58);
    auto& alpha = engine<float>(0xf9a50);
    const auto color = std::array{red, green, blue, alpha};
    red = green = blue = alpha = 1.0f;
    for (const short index : visible) {
        if (index < 0 || index >= 300) continue;
        const auto object = rectangle(engine<uint64_t>(0x54a068 + static_cast<uintptr_t>(index) * 0x324));
        if (object.right <= object.left || object.bottom <= object.top) continue;
        const int x = (object.left + object.right - marker_size) / 2;
        const int y = std::max<int>(view.top, object.top - marker_size - 1);
        if (x < view.left || x + marker_size > view.right || y + marker_size > view.bottom) continue;
        const Rect dest{static_cast<short>(y + offset_y), static_cast<short>(x + offset_x),
                        static_cast<short>(y + offset_y + marker_size), static_cast<short>(x + offset_x + marker_size)};
        reinterpret_cast<Blit>(module_base + 0x9fe0)(raw, src, 0, packed(dest), 0, 0, 0);
    }
    red = color[0];
    green = color[1];
    blue = color[2];
    alpha = color[3];
}

void draw_world_labels() {
    original_world_labels();
    draw_interaction_markers();
}

bool create_enhancement_hooks() {
    const std::array<unsigned char, 7> movement_signature{0x0f, 0xb7, 0x05, 0xe3, 0x2f, 0x10, 0};
    const auto movement_site = reinterpret_cast<void*>(module_base + 0x89c92);
    return (enhancement.movement == 100 ||
            (std::memcmp(movement_site, movement_signature.data(), movement_signature.size()) == 0 &&
             MH_CreateHook(movement_site, reinterpret_cast<void*>(&enhancement_movement_entry),
                           &enhancement_original_movement) == MH_OK)) &&
           (!enhancement.camera ||
            MH_CreateHook(reinterpret_cast<void*>(module_base + 0x4bf70),
                          reinterpret_cast<void*>(&update_scene_cache),
                          reinterpret_cast<void**>(&original_scene_cache)) == MH_OK) &&
           (!enhancement.markers ||
            MH_CreateHook(reinterpret_cast<void*>(module_base + 0xa8380),
                          reinterpret_cast<void*>(&draw_world_labels),
                          reinterpret_cast<void**>(&original_world_labels)) == MH_OK);
}
