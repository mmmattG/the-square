package.path = "./?.lua;./?/init.lua;" .. package.path

local helper = require("tests.helper")
local assert_equal = helper.assert_equal
local run_test = helper.run_test

local prototype_icons = require("lib.prototype_icons")

run_test("utility_sprite_layer keeps rendered size constant across sprite resolutions", function()
  local raw_32 = {
    ["utility-sprites"] = {
      default = {
        parametrise = {
          filename = "__core__/graphics/icons/mip/parametrise.png",
          size = 32,
          mipmap_count = 2
        }
      }
    }
  }
  local raw_64 = {
    ["utility-sprites"] = {
      default = {
        parametrise = {
          filename = "__core__/graphics/icons/parametrise.png",
          size = 64
        }
      }
    }
  }
  local raw_wh = {
    ["utility-sprites"] = {
      default = {
        white_square = {
          filename = "__core__/graphics/white-square.png",
          width = 10,
          height = 10
        }
      }
    }
  }

  local layer_32 = prototype_icons.utility_sprite_layer("parametrise", {target_size = 64 * 0.35, shift = {8, 8}}, raw_32)
  assert_equal(layer_32.icon, "__core__/graphics/icons/mip/parametrise.png", "uses 2.1 mip path")
  assert_equal(layer_32.icon_size, 32, "uses 32px icon_size")
  assert_equal(layer_32.scale, 0.7, "scales 32px icon to 22.4px")
  assert_equal(layer_32.shift[1], 8, "preserves x shift")
  assert_equal(layer_32.shift[2], 8, "preserves y shift")

  local layer_64 = prototype_icons.utility_sprite_layer("parametrise", {target_size = 64 * 0.35}, raw_64)
  assert_equal(layer_64.icon, "__core__/graphics/icons/parametrise.png", "uses 64px path")
  assert_equal(layer_64.icon_size, 64, "uses 64px icon_size")
  assert_equal(layer_64.scale, 0.35, "scales 64px icon to 22.4px")

  local square = prototype_icons.utility_sprite_layer("white_square", {target_size = 20, tint = {r = 1, g = 0, b = 0, a = 1}}, raw_wh)
  assert_equal(square.icon, "__core__/graphics/white-square.png", "reads width/height sprite")
  assert_equal(square.icon_size, 10, "uses square width/height")
  assert_equal(square.scale, 2, "scales 10px square to 20px")
  assert_equal(square.tint.r, 1, "copies tint")
end)

run_test("get_layers handles both single-icon and multi-layer icons prototypes", function()
  local single = {name = "steel-plate", icon = "__base__/graphics/icons/steel-plate.png"}
  local single_layers = prototype_icons.get_layers(single, {scale_multiplier = 0.75, shift = {10, -10}})
  assert_equal(#single_layers, 1, "single icon produces one layer")
  assert_equal(single_layers[1].icon, "__base__/graphics/icons/steel-plate.png", "preserves icon path")
  assert_equal(single_layers[1].icon_size, 64, "defaults icon_size to 64")
  assert_equal(single_layers[1].scale, 0.75, "applies scale multiplier")
  assert_equal(single_layers[1].shift[1], 10, "applies x shift")
  assert_equal(single_layers[1].shift[2], -10, "applies y shift")

  local reskinned = {
    name = "underground-belt",
    icon_size = 128,
    icons = {
      {icon = "__reskin__/belt-base.png"},
      {icon = "__reskin__/belt-mask.png", scale = 0.25, shift = {4, -2}, tint = {r = 1, g = 0.5, b = 0, a = 1}}
    }
  }
  local layers = prototype_icons.get_layers(reskinned, {scale_multiplier = 0.5, shift = {14, 12}})
  assert_equal(#layers, 2, "keeps all layers from reskinned prototype")
  assert_equal(layers[1].icon_size, 128, "inherits prototype icon_size")
  assert_equal(layers[1].scale, 0.25, "adjusts default scale for 128px icon")
  assert_equal(layers[2].scale, 0.125, "multiplies explicit layer scale")
  assert_equal(layers[2].shift[1], 16, "composes x shift")
  assert_equal(layers[2].shift[2], 11, "composes y shift")
end)

run_test("apply_icon copies icon or icons and clears the other field", function()
  local target = {icon = "old.png", icon_size = 32, icons = {{icon = "old-layer.png", icon_size = 64}}}
  prototype_icons.apply_icon(target, {name = "landfill", icon = "__base__/graphics/icons/landfill.png"})
  assert_equal(target.icon, "__base__/graphics/icons/landfill.png", "copies single icon")
  assert_equal(target.icon_size, 64, "defaults icon_size")
  assert_equal(target.icons, nil, "clears stale icons table")

  prototype_icons.apply_icon(target, {
    name = "custom",
    icons = {{icon = "__mod__/a.png", icon_size = 64}}
  })
  assert_equal(target.icon, nil, "clears stale icon field")
  assert_equal(target.icon_size, nil, "clears stale icon_size field")
  assert_equal(target.icons[1].icon, "__mod__/a.png", "copies icons layers")
end)

run_test("find_item_like checks both item and tool prototypes", function()
  local raw = {
    item = {["metallurgic-science-pack"] = {name = "metallurgic-science-pack", icon = "a.png"}},
    tool = {["modded-pack"] = {name = "modded-pack", icon = "b.png"}}
  }
  assert_equal(prototype_icons.find_item_like("metallurgic-science-pack", raw).icon, "a.png", "finds 2.1 item science pack")
  assert_equal(prototype_icons.find_item_like("modded-pack", raw).icon, "b.png", "finds legacy tool science pack")
  assert_equal(prototype_icons.find_item_like("missing", raw), nil, "returns nil when missing")
end)

run_test("mod Lua files do not hardcode vanilla or DLC asset paths", function()
  local files = {
    "data.lua",
    "control.lua",
    "settings.lua",
    "prototypes/eggs.lua",
    "prototypes/managed_lines.lua",
    "prototypes/research.lua",
    "prototypes/tips.lua",
    "lib/managed_line_definitions.lua",
    "lib/planet_catalog.lua",
    "lib/prototype_icons.lua"
  }

  for _, path in ipairs(files) do
    local handle = assert(io.open(path, "r"), "could not open " .. path)
    local content = handle:read("*a")
    handle:close()

    local match = content:match("(__[a-zA-Z0-9_-]+__/[^\n\"']+)")
    assert_equal(match, nil, path .. " should derive vanilla assets from data.raw instead of hardcoding " .. tostring(match))
  end
end)
