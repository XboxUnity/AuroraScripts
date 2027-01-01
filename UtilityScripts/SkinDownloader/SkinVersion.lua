-- Finds out which version of Aurora a skin was made for. Aurora only loads a skin whose skin.meta has the same
-- version as Aurora itself.
local SkinVersion = {}

-- A skin (.xzp) starts with "XUIZ", three numbers, the size of its table of files and how many files there are. Then
-- comes the table, then the files. All numbers have the highest byte first.
local HEADER_SIZE = 22
local TABLE_SIZE_AT = 17
local COUNT_AT = 21
-- An entry in the table: the file's size, where it starts after the table, the length of its name and the name (UTF-16)
local NAME_LENGTH_AT = 8
local NAME_AT = 9
local MAX_META_SIZE = 65536

local function number(data, first, bytes)
    local value = 0
    for i = first, first + bytes - 1 do
        value = value * 256 + data:byte(i)
    end
    return value
end

local function findMeta(file)
    local header = file:read(HEADER_SIZE)
    if header == nil or #header < HEADER_SIZE or header:sub(1, 4) ~= "XUIZ" then
        return nil
    end
    local tableSize = number(header, TABLE_SIZE_AT, 4)
    local files = file:read(tableSize)
    if files == nil or #files < tableSize then
        return nil
    end
    local entry = 1
    for _ = 1, number(header, COUNT_AT, 2) do
        if entry + NAME_LENGTH_AT > tableSize then
            return nil
        end
        local nameSize = files:byte(entry + NAME_LENGTH_AT) * 2
        local name = files:sub(entry + NAME_AT, entry + NAME_AT + nameSize - 1):gsub("%z", "")
        if name:lower() == "skin.meta" then
            return HEADER_SIZE + tableSize + number(files, entry + 4, 4), number(files, entry, 4)
        end
        entry = entry + NAME_AT + nameSize
    end
    return nil
end

-- The version of Aurora the skin says it is for, such as "0.7", or nil if that can't be read
function SkinVersion.read(path)
    local file, message = io.open(path, "rb")
    if file == nil then
        print("Can't open " .. path .. ": " .. tostring(message))
        return nil
    end
    local meta = nil
    local start, size = findMeta(file)
    if start ~= nil and size <= MAX_META_SIZE then
        file:seek("set", start)
        meta = file:read(size)
    end
    file:close()
    if meta == nil then
        print("There is no skin.meta to read in " .. path)
        return nil
    end
    return meta:match('"auroraver"%s*:%s*"([^"]+)"')
end

-- The version of the Aurora that is running, written as in skin.meta
function SkinVersion.current()
    local version = Aurora.GetDashVersion()
    return version.Major .. "." .. version.Minor
end

return SkinVersion
