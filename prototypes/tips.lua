-- Tips and tricks pages that explain the rules of The Square.
local prototype_icons = require("lib.prototype_icons")

local CATEGORY = "the-square-rules"

local pages = {
  {name = "the-square-mod", icon_source = {"item", "landfill"}, is_title = true},
  {name = "the-square-overview", icon_source = {"virtual-signal", "signal-info"}},
  {name = "the-square-expansion-research", icon_source = {"item", "landfill"}},
  {name = "the-square-ingress-lines", icon_source = {"item", "transport-belt"}},
  {name = "the-square-uranium-egress", icon_source = {"fluid", "sulfuric-acid"}},
  {name = "the-square-research-and-rewards", icon_source = {"item-like", "utility-science-pack"}},
  {name = "the-square-anchor-upgrades", icon_source = {"item", "fast-transport-belt"}}
}

local prototypes = {
  {
    type = "tips-and-tricks-item-category",
    name = CATEGORY,
    order = "o[the-square]"
  }
}

for index, page in ipairs(pages) do
  local prototype = {
    type = "tips-and-tricks-item",
    name = page.name,
    -- Keep the pages in list order, with the title first.
    order = string.char(string.byte("a") + index - 1),
    category = CATEGORY,
    starting_status = "unlocked",
    indent = not page.is_title and 1 or nil,
    is_title = page.is_title,
    localised_name = {"tips-and-tricks-item-name." .. page.name},
    localised_description = {"tips-and-tricks-item-description." .. page.name}
  }

  local source = prototype_icons.require_prototype(page.icon_source[1], page.icon_source[2])
  prototype_icons.apply_icon(prototype, source)

  prototypes[#prototypes + 1] = prototype
end

data:extend(prototypes)
