local Gizmo = {};         -- public namespace
local GP = {};            -- private namespace
local Xui = {};

-- Shown at the top of the screen. Backgrounds have no versions worth showing
local function title( scriptData, tipo )
  local text = scriptData.nombre;
  if tipo ~= "backgrounds" and scriptData.version ~= "" then
    text = text .. " v" .. scriptData.version;
  end
  return text .. " by " .. scriptData.autor;
end

function Gizmo.run( scriptData, tipo )
  local hGizmo = GizmoUI.CreateInstance();
  if hGizmo ~= nil then
    hGizmo:RegisterCallback( XuiMessage.Init, GP.fnOnInit ); 
    hGizmo:RegisterCallback( XuiMessage.Command, GP.fnOnCommand );    
    return hGizmo:InvokeUI(Script.GetBasePath(), title( scriptData, tipo ), "scene.xur", "skin.xur", scriptData );
  end
end

function GP.fnOnInit( this, initData )
  Xui["Captura"] = this:RegisterControl( XuiObject.Image, "Captura" );

  this:SetCommandEnabled( GizmoCommand.A, true );
  this:SetCommandText( GizmoCommand.A, "Download" );
  
  this:SetCommandEnabled( GizmoCommand.X, true );
  this:SetCommandText( GizmoCommand.X, "More info" );
  
  -- Apply screenshot
  Xui.Captura:SetImagePath( "screenshots\\" .. initData.id .. "_" .. initData.version .. ".jpg" );
end


function GP.fnOnCommand( this, commandType )
  if commandType == GizmoCommand.A then
    -- A button was pressed- so let's dismiss our UI and download
    this:Dismiss("download");  
  end
  if commandType == GizmoCommand.X then
	this:Dismiss("moreinfo");
  end
end 

-- Return our script functionality
return Gizmo;