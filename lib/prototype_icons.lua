-- Resolves prototype icons and utility sprites from Factorio's data.raw so this
-- mod never hardcodes vanilla graphic paths or pixel dimensions that can move
-- between Factorio updates (or get reskinned by other mods).
local prototype_icons = {}

local DEFAULT_ICON_SIZE = 64

local function get_data_raw(data_raw)
  return data_raw or (data and data.raw)
end

local function copy_table(value)
  if type(value) ~= "table" then
    return value
  end

  local copy = {}

  for k, v in pairs(value) do
    copy[k] = copy_table(v)
  end

  return copy
end

-- Science packs moved from "tool" to "item" in Factorio 2.1, though mods may
-- still define tool-type packs.
function prototype_icons.find_item_like(name, data_raw)
  local raw = get_data_raw(data_raw)

  if not raw then
    return nil
  end

  return (raw.item and raw.item[name])
    or (raw.tool and raw.tool[name])
    or nil
end

function prototype_icons.require_prototype(kind, name, data_raw)
  local raw = get_data_raw(data_raw)
  local prototype = kind == "item-like"
    and prototype_icons.find_item_like(name, raw)
    or (raw and raw[kind] and raw[kind][name])

  if not prototype then
    error("Missing " .. kind .. " prototype: " .. tostring(name))
  end

  return prototype
end

-- Returns a fresh list of normalized IconData layers for any prototype using
-- either `icon` or `icons`.
function prototype_icons.get_layers(prototype, options)
  options = options or {}
  local scale_multiplier = options.scale_multiplier or 1
  local shift_offset = options.shift
  local tint = options.tint
  local source_layers

  if prototype.icons then
    source_layers = prototype.icons
  elseif prototype.icon then
    source_layers = {
      {
        icon = prototype.icon,
        icon_size = prototype.icon_size or DEFAULT_ICON_SIZE
      }
    }
  else
    error("Prototype " .. tostring(prototype.name) .. " has neither icon nor icons")
  end

  local layers = {}

  for _, source_layer in ipairs(source_layers) do
    local layer = copy_table(source_layer)
    local icon_size = layer.icon_size or prototype.icon_size or DEFAULT_ICON_SIZE

    layer.icon_size = icon_size

    if scale_multiplier ~= 1 then
      -- When an explicit scale was provided (either on the source layer or as
      -- an explicit target scale), multiply it. Otherwise Factorio's default
      -- icon scale is 32 / icon_size, except when caller passes explicit_scale.
      if layer.scale ~= nil then
        layer.scale = layer.scale * scale_multiplier
      else
        layer.scale = (DEFAULT_ICON_SIZE / icon_size) * scale_multiplier
      end
    end

    if shift_offset then
      local base_shift = layer.shift or {0, 0}
      local base_x = base_shift[1] or base_shift.x or 0
      local base_y = base_shift[2] or base_shift.y or 0

      layer.shift = {
        base_x * scale_multiplier + shift_offset[1],
        base_y * scale_multiplier + shift_offset[2]
      }
    end

    if tint then
      layer.tint = copy_table(tint)
    end

    layers[#layers + 1] = layer
  end

  return layers
end

-- Appends all icon layers from `prototype` into `target_layers`.
function prototype_icons.append_layers(target_layers, prototype, options)
  for _, layer in ipairs(prototype_icons.get_layers(prototype, options)) do
    target_layers[#target_layers + 1] = layer
  end

  return target_layers
end

-- Copies icon/icon_size or icons from `source` onto `target`, clearing the
-- mutually exclusive field so Factorio sees one unambiguous icon definition.
function prototype_icons.apply_icon(target, source)
  if source.icons then
    target.icons = prototype_icons.get_layers(source)
    target.icon = nil
    target.icon_size = nil
  elseif source.icon then
    target.icon = source.icon
    target.icon_size = source.icon_size or DEFAULT_ICON_SIZE
    target.icons = nil
  else
    error("Prototype " .. tostring(source.name) .. " has neither icon nor icons")
  end

  return target
end

local function get_sprite_size(sprite)
  if type(sprite.size) == "number" then
    return sprite.size
  end

  if type(sprite.size) == "table" then
    return sprite.size[1] or sprite.size.x
  end

  if sprite.width and sprite.height and sprite.width == sprite.height then
    return sprite.width
  end

  return nil
end

-- Builds a single IconData layer from a Factorio utility sprite (such as
-- "parametrise" or "white_square"), keeping its rendered size constant even if
-- Factorio changes the sprite's source resolution (e.g. 64px -> 32px mipmap).
function prototype_icons.utility_sprite_layer(sprite_name, options, data_raw)
  options = options or {}
  local raw = get_data_raw(data_raw)
  local utility_sprites = raw and raw["utility-sprites"] and raw["utility-sprites"].default
  local sprite = utility_sprites and utility_sprites[sprite_name]

  if not (sprite and sprite.filename) then
    error("Missing utility-sprite: " .. tostring(sprite_name))
  end

  local sprite_size = get_sprite_size(sprite)

  if not sprite_size or sprite_size <= 0 then
    error("Utility sprite " .. tostring(sprite_name) .. " does not have a square icon size")
  end

  local layer = {
    icon = sprite.filename,
    icon_size = sprite_size
  }

  if options.target_size then
    layer.scale = options.target_size / sprite_size
  elseif options.scale then
    layer.scale = options.scale
  end

  if options.shift then
    layer.shift = copy_table(options.shift)
  end

  if options.tint then
    layer.tint = copy_table(options.tint)
  end

  return layer
end

return prototype_icons
